import heapq
import itertools
import random
from collections import Counter

import numpy as np
import pandas as pd

from algorithms import can, pingpong


def workload(config, zones):
    rng = np.random.default_rng(config.seed + 1)
    starts = rng.integers(0, config.nodes, config.requests)
    targets = rng.integers(0, config.nodes, config.requests)
    points = []
    for zone in targets:
        x1, y1, x2, y2 = zones[zone]
        points.append((rng.uniform(x1, x2), rng.uniform(y1, y2)))
    return starts, targets, points


def schedule(config, scenario):
    rng = random.Random(config.seed + 2)
    nodes = set(range(config.nodes))
    middle = config.requests // 2
    result = {}
    failed = set()
    if scenario == 'dynamic':
        for step in sorted(set(range(config.churn_interval, config.requests, config.churn_interval)) | {middle}):
            if step == middle or not failed:
                available = sorted(nodes - failed)
                failed = set(rng.sample(available, config.failures))
            else:
                count = min(5, config.failures)
                restored = set(rng.sample(sorted(failed), count))
                entering = set(rng.sample(sorted(nodes - failed), count))
                failed = (failed - restored) | entering
            result[step] = set(failed)
    elif scenario == 'mass':
        result[middle] = set(rng.sample(sorted(nodes), config.failures))
    return result


class Simulation:
    def __init__(self, config, zones, base, data, scenario, algorithm):
        self.config, self.zones, self.base, self.data = config, zones, base, data
        self.scenario, self.algorithm = scenario, algorithm
        self.queue = []
        self.deliveries = {}
        self.serial = itertools.count()
        self.now = 0.0
        self.active = set(base.nodes)
        self.incarnation = [0] * config.nodes
        self.heartbeat_serial = itertools.count()
        self.pending_heartbeats = {}
        self.owner = list(range(config.nodes))
        self.owned = [{i} for i in range(config.nodes)]
        self.tables = [{n: (n,) for n in base[i]} for i in range(config.nodes)]
        self.requests = {}
        self.records = []
        self.maintenance = Counter()
        self.initial_starts, self.targets, self.points = data

    def event(self, when, kind, *args):
        heapq.heappush(self.queue, (when, next(self.serial), kind, args))

    def send(self, src, dst, kind, payload, control=False):
        if src not in self.active:
            return
        if control:
            window = int(self.now // (self.config.window * self.config.request_interval))
            message_id = (window, kind)
            self.maintenance[(window, kind, False)] += 1
        else:
            request = self.requests.get(payload[0])
            if request is None:
                return
            request['messages'] += 1
            message_id = None
        delivery_time = round(self.now + self.config.link_delay, 9)
        if delivery_time not in self.deliveries:
            self.deliveries[delivery_time] = []
            self.event(delivery_time, 'deliveries', delivery_time)
        self.deliveries[delivery_time].append((src, dst, self.incarnation[dst], kind, payload, message_id))

    def announce(self, src, destinations):
        for dst in sorted(set(destinations) - {src}):
            self.send(src, dst, 'update', (tuple(sorted(self.owned[src])),), True)

    def change_membership(self, failed):
        old_failed = set(self.base.nodes) - self.active
        for node in sorted(failed - old_failed):
            self.active.remove(node)
            self.incarnation[node] += 1
            for zone in sorted(self.owned[node] | {node}):
                candidates = sorted(set(self.base[zone]) - {node})
                for rank, candidate in enumerate(candidates):
                    self.event(self.now + self.config.repair_delay + rank * 0.1, 'detect', zone, node, candidate, self.incarnation[node])
        for node in sorted(old_failed - failed):
            self.active.add(node)
            self.incarnation[node] += 1
            for neighbor in sorted(self.base[node]):
                self.send(node, neighbor, 'update', (tuple(sorted(self.owned[node])),), True)
            holder = self.owner[node]
            if holder == node:
                self.announce(node, self.base[node])
            else:
                self.send(node, holder, 'return', (node, self.incarnation[node]), True)

    def transfer(self, zone, old, new):
        if self.owner[zone] != old or new not in self.active:
            return
        self.owned[old].discard(zone)
        self.owned[new].add(zone)
        self.owner[zone] = new
        if old in self.active:
            self.announce(old, set(self.tables[old]) | set(self.base[zone]))
        self.announce(new, set(self.tables[new]) | set(self.base[zone]))

    def start(self, number):
        start = int(self.initial_starts[number])
        if start not in self.active:
            start = min(self.active, key=lambda x: ((x - start) % self.config.nodes))
        request = {'start': start, 'target': int(self.targets[number]), 'point': self.points[number], 'time': self.now,
                   'messages': 0, 'parent': {start: None}, 'depth': {start: 0}, 'visited': {start},
                   'active_nodes': len(self.active), 'state_size': sum(len(self.tables[n]) for n in self.active) / len(self.active)}
        self.requests[number] = request
        self.event(self.now + self.config.timeout, 'timeout', number)
        self.visit(number, start, 0)

    def finish(self, number, success, hops=None):
        request = self.requests.pop(number, None)
        if request is None:
            return
        self.records.append((self.scenario, self.algorithm, number, request['time'], request['start'], request['target'],
                             success, hops, self.now - request['time'], request['messages'], request['active_nodes'], request['state_size']))

    def visit(self, number, node, depth):
        request = self.requests.get(number)
        if request is None or node not in self.active:
            return
        if request['target'] in self.owned[node]:
            parent = request['parent'][node]
            if parent is None:
                self.finish(number, True, depth)
            else:
                self.send(node, parent, 'pong', (number, depth), False)
            return
        if self.algorithm == 'CAN':
            neighbor = can.next_node(request['point'], self.owned[node], self.tables[node], request['visited'], self.zones)
            if neighbor is not None:
                request['visited'].add(neighbor)
                request['parent'][neighbor] = node
                request['depth'][neighbor] = depth + 1
                self.send(node, neighbor, 'query', (number, depth + 1), False)
        else:
            for neighbor in pingpong.neighbors(self.tables[node]):
                self.send(node, neighbor, 'ping', (number, depth + 1), False)

    def message(self, src, dst, incarnation, kind, payload, message_id):
        if dst not in self.active or self.incarnation[dst] != incarnation:
            return
        if message_id is not None:
            window, control_kind = message_id
            self.maintenance[(window, control_kind, False)] -= 1
            self.maintenance[(window, control_kind, True)] += 1
        if kind in ('query', 'ping'):
            number, depth = payload
            request = self.requests.get(number)
            if request is None:
                return
            if kind == 'ping':
                if dst in request['visited']:
                    return
                request['visited'].add(dst)
                request['parent'][dst] = src
                request['depth'][dst] = depth
            self.visit(number, dst, depth)
        elif kind == 'pong':
            number, hops = payload
            request = self.requests.get(number)
            if request is None:
                return
            if dst == request['start']:
                self.finish(number, True, hops)
            else:
                self.send(dst, request['parent'][dst], 'pong', (number, hops), False)
        elif kind == 'update':
            self.tables[dst][src] = payload[0]
            self.send(dst, src, 'update_ack', (tuple(sorted(self.owned[dst])),), True)
        elif kind == 'update_ack':
            self.tables[dst][src] = payload[0]
        elif kind == 'probe':
            self.send(dst, src, 'probe_ack', payload, True)
        elif kind == 'heartbeat':
            token, known = payload
            self.tables[dst][src] = known
            self.send(dst, src, 'heartbeat_ack', (token, tuple(sorted(self.owned[dst]))), True)
        elif kind == 'heartbeat_ack':
            token, known = payload
            if self.pending_heartbeats.pop(token, None) is not None:
                self.tables[dst][src] = known
        elif kind == 'claim':
            self.send(dst, src, 'claim_ack', payload, True)
        elif kind == 'claim_ack':
            zone, old, epoch = payload
            if self.incarnation[old] == epoch and old not in self.active:
                self.transfer(zone, old, dst)
        elif kind == 'return':
            zone, epoch = payload
            if self.owner[zone] == dst:
                self.send(dst, src, 'return_ack', (zone, epoch, dst), True)
        elif kind == 'return_ack':
            zone, epoch, old = payload
            if self.incarnation[dst] == epoch:
                self.transfer(zone, old, dst)

    def run(self):
        for i in range(self.config.requests):
            self.event(i * self.config.request_interval, 'start', i)
        for step, failed in schedule(self.config, self.scenario).items():
            self.event(step * self.config.request_interval, 'membership', failed)
        self.event(self.config.refresh_interval / 2, 'refresh')
        horizon = (self.config.requests - 1) * self.config.request_interval + self.config.timeout
        while self.queue:
            self.now, _, kind, args = heapq.heappop(self.queue)
            if self.now > horizon:
                break
            if kind == 'start':
                self.start(*args)
            elif kind == 'timeout':
                self.finish(args[0], False)
            elif kind == 'membership':
                self.change_membership(*args)
            elif kind == 'refresh':
                for node in sorted(self.active):
                    known = tuple(sorted(self.owned[node]))
                    for peer in sorted(self.tables[node]):
                        token = next(self.heartbeat_serial)
                        self.pending_heartbeats[token] = (node, peer, self.incarnation[node])
                        self.send(node, peer, 'heartbeat', (token, known), True)
                        self.event(self.now + 3 * self.config.link_delay, 'heartbeat_timeout', token)
                self.event(self.now + self.config.refresh_interval, 'refresh')
            elif kind == 'heartbeat_timeout':
                pending = self.pending_heartbeats.pop(args[0], None)
                if pending is not None:
                    node, peer, epoch = pending
                    if node in self.active and self.incarnation[node] == epoch:
                        self.tables[node].pop(peer, None)
            elif kind == 'deliveries':
                for message in self.deliveries.pop(args[0]):
                    self.message(*message)
            elif kind == 'detect':
                zone, old, candidate, epoch = args
                if old not in self.active and self.incarnation[old] == epoch:
                    if candidate in self.active and (old in self.tables[candidate] or self.owner[zone] == old):
                        self.send(candidate, old, 'probe', (zone, old, epoch), True)
                        self.event(self.now + 2 * self.config.link_delay, 'claim', zone, old, candidate, epoch)
                    if self.owner[zone] == old:
                        self.event(self.now + self.config.repair_delay, 'detect', zone, old, candidate, epoch)
            elif kind == 'claim':
                zone, old, candidate, epoch = args
                if candidate in self.active and old not in self.active and self.incarnation[old] == epoch:
                    self.tables[candidate].pop(old, None)
                    if self.owner[zone] == old:
                        for peer in sorted(set(self.base[zone]) - {candidate, old}):
                            self.send(candidate, peer, 'claim', (zone, old, epoch), True)
        columns = ['scenario', 'algorithm', 'request', 'time_s', 'start', 'target_zone', 'success', 'hops', 'latency_s', 'messages', 'active_nodes', 'state_size']
        control_columns = ['scenario', 'algorithm', 'time_s', 'kind', 'delivered', 'messages']
        control = [(self.scenario, self.algorithm, window * self.config.window * self.config.request_interval,
                    kind, delivered, count)
                   for (window, kind, delivered), count in sorted(self.maintenance.items()) if count]
        return pd.DataFrame(self.records, columns=columns), pd.DataFrame(control, columns=control_columns)


def run(config, zones, base, data, scenario, algorithm):
    return Simulation(config, zones, base, data, scenario, algorithm).run()
