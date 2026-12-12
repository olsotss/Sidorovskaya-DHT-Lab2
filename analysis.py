from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import networkx as nx


def save(path):
    plt.tight_layout()
    plt.savefig(path, dpi=300)
    plt.close()


def analyse(path, config, zones, graph):
    path = Path(path)
    data = pd.read_csv(path / 'requests.csv')
    controls = pd.read_csv(path / 'maintenance.csv')
    data['window'] = data['request'] // config.window
    success = data[data.success]
    summary = success.groupby(['scenario', 'algorithm'])[['hops', 'latency_s', 'messages', 'state_size']].agg(['mean', 'std', 'median', 'min', 'max'])
    summary.to_csv(path / 'summary_success.csv')
    total = data.groupby(['scenario', 'algorithm']).agg(requests=('success', 'size'), success_rate=('success', 'mean'), messages_all_mean=('messages', 'mean'), failed=('success', lambda x: (~x).sum()))
    total.to_csv(path / 'summary_all.csv')
    windows = data.groupby(['scenario', 'algorithm', 'window']).agg(time_s=('time_s', 'mean'), success_rate=('success', 'mean'), state_size=('state_size', 'mean'), active_nodes=('active_nodes', 'mean'), request_count=('success', 'size'))
    ok_windows = success.groupby(['scenario', 'algorithm', 'window'])[['hops', 'latency_s', 'messages']].mean()
    windows = windows.join(ok_windows).reset_index()
    controls['window'] = (controls.time_s / (config.window * config.request_interval)).astype(int)
    control_windows = controls.groupby(['scenario', 'algorithm', 'window']).messages.sum().rename('maintenance_messages')
    windows = windows.join(control_windows, on=['scenario', 'algorithm', 'window'])
    windows['maintenance_messages'] = windows['maintenance_messages'].fillna(0)
    windows['maintenance_rate'] = windows['maintenance_messages'] / (windows['request_count'] * config.request_interval * windows['active_nodes'])
    windows.to_csv(path / 'time_windows.csv', index=False)
    recovery = []
    middle = config.requests // 2
    for scenario in ('dynamic', 'mass'):
        for algorithm in ('CAN', 'ping-pong'):
            subset = windows[(windows.scenario == scenario) & (windows.algorithm == algorithm)]
            failure_time = middle * config.request_interval
            before = subset[(subset.window + 1) * config.window * config.request_interval <= failure_time]
            baseline = before.success_rate.mean()
            after = subset[(subset.window * config.window * config.request_interval >= failure_time) & (subset.request_count == config.window)]
            recovered = None
            streak = 0
            for row in after.itertuples():
                streak = streak + 1 if row.success_rate >= baseline * config.recovery_fraction else 0
                if streak >= config.recovery_windows:
                    recovered = (row.window + 1) * config.window * config.request_interval - middle * config.request_interval
                    break
            recovery.append((scenario, algorithm, baseline, recovered))
    recovery_frame = pd.DataFrame(recovery, columns=['scenario', 'algorithm', 'baseline_success_rate', 'recovery_time_s'])
    recovery_frame.to_csv(path / 'recovery.csv', index=False)
    pivot_recovery = recovery_frame.pivot(index='scenario', columns='algorithm', values='recovery_time_s')
    ax = pivot_recovery.fillna(0).plot.bar(rot=0, title='Время восстановления')
    ax.set_xlabel('Сценарий')
    ax.set_ylabel('Время восстановления, с')
    for i, scenario in enumerate(pivot_recovery.index):
        for j, algorithm in enumerate(pivot_recovery.columns):
            if pd.isna(pivot_recovery.loc[scenario, algorithm]):
                ax.annotate('Нет восстановления', (i + (j - 0.5) * 0.25, 0), rotation=90, fontsize=7)
    save(path / 'recovery_comparison.png')
    labels = {'stable': 'Стабильная сеть', 'dynamic': 'Динамическая сеть', 'mass': 'Массовый отказ'}
    for scenario, label in labels.items():
        fig, ax = plt.subplots()
        for algorithm in ('CAN', 'ping-pong'):
            values = success[(success.scenario == scenario) & (success.algorithm == algorithm)].hops
            if not values.empty:
                ax.hist(values, bins=np.arange(0, values.max() + 2) - 0.5, alpha=0.55, density=True, label=algorithm)
        ax.set(title=label, xlabel='Количество переходов, hops', ylabel='Доля успешных запросов')
        ax.legend()
        save(path / f'hops_{scenario}.png')
    metrics = {'hops': ('Число переходов', 'переходы'), 'latency_s': ('Задержка поиска', 'с'), 'messages': ('Трафик поиска', 'сообщения'), 'state_size': ('Размер таблицы соседей', 'записи'), 'success_rate': ('Доля успешных поисков', 'доля'), 'maintenance_rate': ('Стоимость поддержки', 'сообщения / узел / с')}
    for metric, (title, unit) in metrics.items():
        for scenario, label in labels.items():
            subset = windows[windows.scenario == scenario]
            fig, ax = plt.subplots()
            for algorithm in ('CAN', 'ping-pong'):
                values = subset[subset.algorithm == algorithm]
                ax.plot(values.time_s, values[metric], label=algorithm)
            ax.set(title=f'{title}: {label}', xlabel='Время моделирования, с', ylabel=f'{title}, {unit}')
            ax.legend()
            save(path / f'{metric}_{scenario}_time.png')
        pivot = windows.groupby(['scenario', 'algorithm'])[metric].mean().unstack()
        ax = pivot.plot.bar(rot=0, title=title)
        ax.set_xlabel('Сценарий')
        ax.set_ylabel(f'{title}, {unit}')
        ax.set_xticklabels([labels[x] for x in pivot.index], rotation=15)
        save(path / f'{metric}_comparison.png')
    fig, ax = plt.subplots(figsize=(10, 10))
    positions = {i: ((z[0] + z[2]) / 2, (z[1] + z[3]) / 2) for i, z in enumerate(zones)}
    nx.draw_networkx_edges(graph, positions, ax=ax, width=0.2, alpha=0.4)
    nx.draw_networkx_nodes(graph, positions, ax=ax, node_size=2)
    ax.set(title='Топология соседства зон CAN', xlabel='Координата X', ylabel='Координата Y')
    ax.set_axis_on()
    save(path / 'topology.png')
