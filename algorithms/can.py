from network import distance


def next_node(point, own_zones, table, visited, zones):
    if not own_zones:
        return None
    here = min(distance(zones[z], *point) for z in own_zones)
    choices = [(min(distance(zones[z], *point) for z in known), node)
               for node, known in table.items() if node not in visited and known]
    if not choices:
        return None
    best_distance, node = min(choices)
    return node if best_distance < here else None
