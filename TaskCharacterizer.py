# Copyright 2024 Carnegie Mellon University
# [License header unchanged...]

import argparse
import os
import time
from typing import Dict, Any, Optional, List


def main():
    parser = argparse.ArgumentParser(
        description='Compile TTPython program(s) to DFG. Supports single or multiple files.')

    parser.add_argument('files', metavar='F', type=str, nargs='+',
                        help='file(s) to compile (2+ files triggers SSPG combination)')
    parser.add_argument(
        '-o', '--out', nargs='?', default='./output',
        help='output directory for compiled program(s)')
    parser.add_argument(
        '--ast', action='store_true',
        help='print the compiled program\'s AST')
    parser.add_argument(
        '-g', '--graph', action='store_true',
        help='show the compiled program\'s dataflow graph')
    parser.add_argument(
        '--print_graph', action='store_true',
        help='print a textual representation of the graph')
    parser.add_argument(
        '-d', '--debug', action='store_true',
        help='show debug information')
    parser.add_argument(
        '--app-ids', type=str, nargs='*', default=None,
        help='application identifiers for multi-file compilation (must match file count)')
    parser.add_argument(
        '--priorities', type=int, nargs='*', default=None,
        help='priorities for multi-file compilation (lower=higher priority)')

    args = parser.parse_args()

    from ticktalkpython.Compiler import TTCompile
    from ticktalkpython.Compiler import dump_pickle
    from ticktalkpython.Compiler import draw_graph
    from ticktalkpython.Compiler import print_text_graph

    import ticktalkpython.DebugLogger as log
    log.set_base_logger_info()
    if args.debug:
        log.set_base_logger_debug()

    out_path = args.out
    if not out_path.endswith('/'):
        out_path = out_path + '/'
    os.makedirs(out_path, exist_ok=True)

    # Validate all files are Python
    for file_path in args.files:
        if not file_path.endswith('.py'):
            print(f"Error: {file_path} is not a Python file")
            return 1

    # Single file: standard compilation
    if len(args.files) == 1:
        return _compile_single(args.files[0], out_path, args)

    # Multiple files: compile each, then combine via SSPG
    return _compile_multiple(args.files, out_path, args)


def _compile_single(file_path: str, out_path: str, args) -> int:
    """Compile a single TTPython file."""
    from ticktalkpython.Compiler import TTCompile, dump_pickle, draw_graph, print_text_graph

    file_name = os.path.basename(file_path)[:-3]
    pickle_path = f"{out_path}{file_name}.pickle"
    graph_file_path = f"{out_path}{file_name}.png"

    print(f"Compiling '{file_name}'")
    graph = TTCompile(file_path, os.path.dirname(file_path))
    _embed_task_characterization(graph)

    dump_pickle(graph, pickle_path)
    print(f"Compiled output: {pickle_path}")

    if args.print_graph:
        print_text_graph(graph)
    if args.graph:
        draw_graph(graph, graph_file_path)

    return 0


def _compile_multiple(file_paths: List[str], out_path: str, args) -> int:
    """
    Compile multiple TTPython files and combine via SSPG.
    
    Pipeline: compile each → embed characterization → combine → save combined graph
    """
    from ticktalkpython.Compiler import TTCompile, dump_pickle, draw_graph
    from ticktalkpython.Combiner import combine, print_summary

    graphs = []
    file_names = []

    # Step 1: Compile each file individually
    print(f"\n{'='*60}")
    print(f"Multi-App Compilation: {len(file_paths)} files")
    print(f"{'='*60}\n")

    for file_path in file_paths:
        file_name = os.path.basename(file_path)[:-3]
        file_names.append(file_name)

        print(f"[1/3] Compiling '{file_name}'...")
        graph = TTCompile(file_path, os.path.dirname(file_path))
        _embed_task_characterization(graph)
        graphs.append(graph)

        # Save individual graph too
        individual_pickle = f"{out_path}{file_name}.pickle"
        dump_pickle(graph, individual_pickle)
        print(f"      Individual graph saved: {individual_pickle}")

    # Step 2: Generate app_ids and priorities
    if args.app_ids:
        if len(args.app_ids) != len(graphs):
            print(f"Error: --app-ids count ({len(args.app_ids)}) must match file count ({len(graphs)})")
            return 1
        app_ids = args.app_ids
    else:
        # Auto-generate from file names
        app_ids = [name.replace('eval_', '').replace('_', '') for name in file_names]

    if args.priorities:
        if len(args.priorities) != len(graphs):
            print(f"Error: --priorities count ({len(args.priorities)}) must match file count ({len(graphs)})")
            return 1
        priorities = args.priorities
    else:
        priorities = list(range(len(graphs)))

    # Step 3: Combine via SSPG
    print(f"\n[2/3] Combining {len(graphs)} graphs via SSPG unordered parallel composition...")
    print(f"      App IDs: {app_ids}")
    print(f"      Priorities: {priorities}")

    combined = combine(*graphs, app_ids=app_ids, priorities=priorities)

    # Step 4: Save combined graph
    combined_pickle = f"{out_path}combined_graph.pickle"
    dump_pickle(combined, combined_pickle)
    print(f"\n[3/3] Combined graph saved: {combined_pickle}")

    # Print summary
    print_summary(combined)

    # Optional visualization
    if args.graph:
        combined_png = f"{out_path}combined_graph.png"
        try:
            _visualize_combined(combined, combined_png)
            print(f"\nVisualization saved: {combined_png}")
        except Exception as e:
            print(f"\nVisualization skipped: {e}")

    print(f"\n{'='*60}")
    print(f"Multi-App Compilation Complete")
    print(f"{'='*60}")
    print(f"Combined graph: {combined_pickle}")
    print(f"Ready for: SmartMapper → RuntimeManager deployment")
    print(f"{'='*60}\n")

    return 0


def _visualize_combined(combined, output_path: str):
    """Generate visualization of combined graph."""
    try:
        import networkx as nx
        import matplotlib.pyplot as plt

        G = nx.DiGraph()

        # Add nodes with colors by app
        colors = ['#4ECDC4', '#45B7D1', '#96CEB4', '#FFEAA7', '#DDA0DD']
        node_colors = []

        for sq in combined.sqs:
            G.add_node(sq.sq_name)
            if sq.sq_name in ['SUPER_TRIGGER', 'BARRIER_JOIN', 'SUPER_RESULT']:
                node_colors.append('#FF6B6B')
            else:
                app_id = combined.get_app_for_sq(sq.sq_name)
                if app_id:
                    idx = combined.app_ids.index(app_id) % len(colors)
                    node_colors.append(colors[idx])
                else:
                    node_colors.append('#CCCCCC')

        # Add edges
        for edge in combined.sspg_edges:
            G.add_edge(edge['source'], edge['target'])

        plt.figure(figsize=(14, 10))
        pos = nx.spring_layout(G, k=2, iterations=50)
        nx.draw(G, pos, with_labels=True, node_color=node_colors,
                node_size=1500, font_size=8, arrows=True)
        plt.title(f"Combined Graph: {combined.graph_name}")
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        plt.close()

    except ImportError:
        raise RuntimeError("networkx/matplotlib not available")


def _embed_task_characterization(graph):
    """Embed task characterization in SQ objects during compilation."""
    for sq in graph.sqs:
        sq.criticality = _infer_criticality(sq)
        sq.execution_time_estimates = _get_execution_estimates(sq)
        sq.energy_cost_estimates = _get_energy_estimates(sq)
    graph.critical_path_sqs = _find_critical_path(graph)


def _infer_criticality(sq):
    """Enhanced criticality using dataflow analysis."""
    func_name = sq.function_name.lower()
    if any(k in func_name for k in ['camera', 'lidar', 'sensor', 'sample', 'read']):
        return "essential"
    elif any(k in func_name for k in ['fusion', 'process', 'filter', 'detect', 'mult', 'add']):
        return "important"
    else:
        return "normal"


def _find_critical_path(graph):
    """Identify SQs on the critical execution path."""
    critical_sqs = set()
    for sq in graph.sqs:
        if not hasattr(sq, 'ipps') or len(sq.ipps) == 0:
            critical_sqs.add(sq.sq_name)
        if hasattr(sq, 'ipps') and len(sq.ipps) > 1:
            critical_sqs.add(sq.sq_name)
    return critical_sqs


def _get_execution_estimates(sq):
    """Generate execution time estimates for different device types."""
    func_name = sq.function_name.lower()
    if any(k in func_name for k in ['camera', 'vision', 'image']):
        base_time = 0.050
    elif any(k in func_name for k in ['lidar', 'fusion']):
        base_time = 0.030
    else:
        base_time = 0.010

    return {
        'edge': base_time * 1.5,
        'normal': base_time,
        'powerful': base_time * 0.5,
        'default': base_time,
        'baseline': base_time * 1000  # milliseconds for multitenancy
    }


def _get_energy_estimates(sq):
    """Generate energy estimates for different device types."""
    time_estimates = _get_execution_estimates(sq)
    power_profiles = {'edge': 2.0, 'normal': 5.0, 'powerful': 100.0, 'default': 5.0}
    return {device: power_profiles.get(device, 5.0) * time 
            for device, time in time_estimates.items() if device != 'baseline'}


if __name__ == "__main__":
    exit(main())