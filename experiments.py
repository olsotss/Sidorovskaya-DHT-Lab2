from pathlib import Path
import argparse
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import pandas as pd

from config import Config
from network import build_network
from simulator import run, workload


def run_case(config, zones, graph, data, scenario, algorithm):
    start = time.perf_counter()
    records, maintenance = run(config, zones, graph, data, scenario, algorithm)
    return records, maintenance, time.perf_counter() - start


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--requests', type=int, default=19900)
    parser.add_argument('--output', default='results_final')
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    config = Config(requests=args.requests)
    path = Path(args.output)
    path.mkdir(parents=True, exist_ok=True)
    zones, graph = build_network(config.nodes, config.seed)
    data = workload(config, zones)
    frames, control = [], []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        tasks = {executor.submit(run_case, config, zones, graph, data, scenario, algorithm): (scenario, algorithm)
                 for scenario in ('stable', 'dynamic', 'mass') for algorithm in ('CAN', 'ping-pong')}
        for task in as_completed(tasks):
            scenario, algorithm = tasks[task]
            records, maintenance, elapsed = task.result()
            frames.append(records)
            control.append(maintenance)
            records.to_csv(path / f'requests_{scenario}_{algorithm}.csv', index=False)
            print(f'{scenario} {algorithm}: {elapsed:.1f} с, успех {records.success.mean():.3f}', flush=True)
    pd.concat(frames, ignore_index=True).to_csv(path / 'requests.csv', index=False)
    pd.concat(control, ignore_index=True).to_csv(path / 'maintenance.csv', index=False)
    from analysis import analyse
    analyse(path, config, zones, graph)


if __name__ == '__main__':
    main()
