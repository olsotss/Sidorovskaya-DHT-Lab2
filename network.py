import random

import networkx as nx


def build_network(count, seed):
    rng = random.Random(seed)
    zones = [(0.0, 0.0, 1.0, 1.0)]
    while len(zones) < count:
        index = max(range(len(zones)), key=lambda i: (zones[i][2] - zones[i][0]) * (zones[i][3] - zones[i][1]))
        x1, y1, x2, y2 = zones[index]
        if x2 - x1 >= y2 - y1:
            mid = (x1 + x2) / 2
            zones[index] = (x1, y1, mid, y2)
            zones.append((mid, y1, x2, y2))
        else:
            mid = (y1 + y2) / 2
            zones[index] = (x1, y1, x2, mid)
            zones.append((x1, mid, x2, y2))
    rng.shuffle(zones)
    graph = nx.Graph()
    graph.add_nodes_from(range(count))
    for i, (x1, y1, x2, y2) in enumerate(zones):
        for j in range(i):
            a, b, c, d = zones[j]
            vertical = (x1 == c or x2 == a) and max(y1, b) < min(y2, d)
            horizontal = (y1 == d or y2 == b) and max(x1, a) < min(x2, c)
            if vertical or horizontal:
                graph.add_edge(i, j)
    return zones, graph


def distance(zone, x, y):
    x1, y1, x2, y2 = zone
    return max(x1 - x, 0, x - x2) ** 2 + max(y1 - y, 0, y - y2) ** 2
