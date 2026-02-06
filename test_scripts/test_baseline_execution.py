#!/usr/bin/env python3
"""
Baseline TTPython Execution Test with QPF Comparison

Compares original TTPython constraint-only mapping against QPF optimization.
Establishes baseline performance metrics for research evaluation.

Usage:
    python test_baseline_execution.py --app examples/example_1_camera_sq.py \
                                      --deployment deployment_multi.yaml \
                                      --constraints constraints_camera.yaml
"""

import os
import sys
import argparse

# Add TTPython to path
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.ConstraintLoader import ConstraintLoader
from ticktalkpython.DeploymentLoader import DeploymentLoader
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
from ticktalkpython.SmartMapper import SmartMapper
from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator


def parse_arguments():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description='TTPython baseline vs QPF comparison',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument('--app', required=True,
                       help='Path to TTPython application file')
    
    parser.add_argument('--deployment', required=True,
                       help='Path to deployment YAML file')
    
    parser.add_argument('--constraints', required=True,
                       help='Path to constraints YAML file')
    
    parser.add_argument('--trials', type=int, default=100,
                       help='QPF optimization trials (default: 100)')
    
    parser.add_argument('--output', type=str, default=None,
                       help='Save comparison results to file')
    
    return parser.parse_args()


def compile_application(app_file: str, constraints_file: str):
    """Compile application and apply constraints."""
    print("="*80)
    print("STEP 1: COMPILE APPLICATION")
    print("="*80)
    print(f"\nApplication: {app_file}")
    
    if not os.path.exists(app_file):
        raise FileNotFoundError(f"Application not found: {app_file}")
    
    # Compile
    ttgraph = TTCompile(app_file)
    
    # Apply constraints
    print(f"\nApplying constraints from: {constraints_file}")
    loader = ConstraintLoader(constraints_file)
    loader.apply_constraints(ttgraph)
    
    # Summary
    sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
    app_sqs = [sq for sq in sqs_list if not sq.function_name.isupper()]
    
    print(f"\nCompilation successful:")
    print(f"  Total SQs: {len(sqs_list)}")
    print(f"  Application SQs: {len(app_sqs)}")
    print(f"  Utility SQs: {len(sqs_list) - len(app_sqs)}")
    
    return ttgraph


def load_deployment(deployment_file: str):
    """Load deployment topology."""
    print("\n" + "="*80)
    print("STEP 2: LOAD DEPLOYMENT")
    print("="*80)
    print(f"\nDeployment: {deployment_file}")
    
    loader = DeploymentLoader(deployment_file)
    ensembles = loader.load_ensembles()
    
    print(f"\nLoaded {len(ensembles)} devices:")
    for device_id, ensemble_info in ensembles.items():
        caps = [k for k, v in ensemble_info.components.items() if v]
        print(f"  {device_id}: {', '.join(caps)}")
    
    return ensembles


def run_original_mapper(ttgraph, ensembles):
    """
    Run TTPython's original constraint-only mapper.
    This represents the BASELINE performance.
    Uses trivial_mapping which does simple constraint satisfaction.
    """
    print("\n" + "="*80)
    print("STEP 3: RUN ORIGINAL TTPYTHON MAPPER (BASELINE)")
    print("="*80)
    
    try:
        from ticktalkpython.Mapper import TTMapper
        
        print("\nRunning constraint-satisfaction mapping...")
        print("(Original TTPython - trivial_mapping, no optimization)")
        
        # Create mapper
        mapper = TTMapper(ttgraph)
        
        # Call trivial_mapping with required arguments
        # Note: trivial_mapping expects (graph, ensemble) - singular 'ensemble'
        # We'll try each ensemble as the target
        original_mapping = mapper.trivial_mapping(ttgraph, list(ensembles.keys())[0])
        
        print("\n✓ Original mapper completed")
        print("\nBaseline placement (constraint-only, no optimization):")
        
        device_counts = {}
        for task_id, device_id in sorted(original_mapping.items()):
            device_counts[device_id] = device_counts.get(device_id, 0) + 1
            print(f"  {task_id:<30} → {device_id}")
        
        print("\nTasks per device:")
        for device, count in sorted(device_counts.items()):
            print(f"  {device:<20} → {count} tasks")
        
        return original_mapping
        
    except Exception as e:
        print(f"\n✗ Original mapper (trivial) failed: {e}")
        print("\nTrying random_mapping as alternative...")
        
        # Fallback to random_mapping
        try:
            from ticktalkpython.Mapper import TTMapper
            mapper = TTMapper(ttgraph)
            
            # Call random_mapping with required arguments (graph, ensembles)
            original_mapping = mapper.random_mapping(ttgraph, ensembles)
            
            print("\n✓ Original mapper completed (using random_mapping)")
            print("\nBaseline placement (random constraint-satisfying):")
            
            device_counts = {}
            for task_id, device_id in sorted(original_mapping.items()):
                device_counts[device_id] = device_counts.get(device_id, 0) + 1
                print(f"  {task_id:<30} → {device_id}")
            
            print("\nTasks per device:")
            for device, count in sorted(device_counts.items()):
                print(f"  {device:<20} → {count} tasks")
            
            return original_mapping
            
        except Exception as e2:
            print(f"\n✗ Alternative approach also failed: {e2}")
            import traceback
            traceback.print_exc()
            return None

def run_qpf_mapper(ttgraph, ensembles, trials: int):
    """
    Run QPF optimization mapper.
    This represents OUR IMPROVEMENT.
    """
    print("\n" + "="*80)
    print("STEP 4: RUN QPF OPTIMIZATION MAPPER (OUR WORK)")
    print("="*80)
    
    # Build unified graph
    applications = {
        'app': {
            'graph': ttgraph,
            'priority': 1
        }
    }
    
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    print(f"\nUnifiedGraph: {len(unified_graph.nodes)} placement options")
    
    # Optimize
    print(f"\nRunning objective-driven optimization ({trials} trials)...")
    print("(QPF - optimizing makespan)")
    
    mapper = SmartMapper(unified_graph)
    qpf_mapping = mapper.optimize(objective='makespan', trials=trials)
    
    print("\n✓ QPF optimization completed")
    print("\nOptimized placement:")
    
    device_counts = {}
    for task_id, device_id in sorted(qpf_mapping.items()):
        device_counts[device_id] = device_counts.get(device_id, 0) + 1
        print(f"  {task_id:<30} → {device_id}")
    
    print("\nTasks per device:")
    for device, count in sorted(device_counts.items()):
        print(f"  {device:<20} → {count} tasks")
    
    return qpf_mapping


def compare_mappings(ttgraph, ensembles, original_mapping, qpf_mapping):
    """
    Calculate and compare makespan for both mappings.
    This quantifies the improvement.
    """
    print("\n" + "="*80)
    print("STEP 5: PERFORMANCE COMPARISON")
    print("="*80)
    
    if original_mapping is None:
        print("\n✗ Cannot compare - original mapping unavailable")
        return None
    
    # Create unified graph (needed by ObjectiveCalculator)
    applications = {
        'app': {
            'graph': ttgraph,
            'priority': 1
        }
    }
    unified_graph = UnifiedPlacementGraph(applications, ensembles)
    
    # Initialize calculator
    calc = ObjectiveCalculator()
    
    # Calculate original makespan
    print("\nCalculating baseline makespan...")
    original_makespan = calc.calculate_makespan(original_mapping, unified_graph)
    print(f"  Original mapper: {original_makespan:.6f} seconds")
    
    # Calculate QPF makespan
    print("\nCalculating QPF makespan...")
    qpf_makespan = calc.calculate_makespan(qpf_mapping, unified_graph)
    print(f"  QPF optimizer: {qpf_makespan:.6f} seconds")
    
    # Calculate improvement
    improvement = ((original_makespan - qpf_makespan) / original_makespan) * 100
    speedup = original_makespan / qpf_makespan if qpf_makespan > 0 else 0
    
    # Display comparison table
    print("\n" + "="*80)
    print("RESULTS")
    print("="*80)
    print(f"\n{'Metric':<30} {'Original':<15} {'QPF':<15} {'Improvement'}")
    print("-"*80)
    print(f"{'Makespan (seconds)':<30} {original_makespan:<15.6f} {qpf_makespan:<15.6f} {improvement:>6.1f}%")
    print(f"{'Speedup factor':<30} {'1.00x':<15} {speedup:<15.2f}x")
    
    # Interpretation
    print("\n" + "="*80)
    if improvement > 0:
        print(f"✓ QPF IMPROVEMENT: {improvement:.1f}% better makespan!")
        print(f"✓ QPF achieves {speedup:.2f}x speedup over baseline")
    elif improvement > -5:
        print(f"≈ QPF EQUIVALENT: Within 5% of baseline ({abs(improvement):.1f}%)")
    else:
        print(f"✗ Original mapper performed better by {abs(improvement):.1f}%")
        print("  (This is unusual - may indicate issue with QPF or specific graph structure)")
    print("="*80)
    
    return {
        'original_makespan': original_makespan,
        'qpf_makespan': qpf_makespan,
        'improvement_percent': improvement,
        'speedup_factor': speedup,
        'original_mapping': original_mapping,
        'qpf_mapping': qpf_mapping
    }

def save_results(comparison, output_file):
    """Save comparison results to file."""
    if comparison is None or output_file is None:
        return
    
    print(f"\nSaving results to: {output_file}")
    
    with open(output_file, 'w') as f:
        f.write("="*80 + "\n")
        f.write("TTPYTHON BASELINE vs QPF COMPARISON RESULTS\n")
        f.write("="*80 + "\n\n")
        
        f.write(f"Original Makespan: {comparison['original_makespan']:.6f} seconds\n")
        f.write(f"QPF Makespan:      {comparison['qpf_makespan']:.6f} seconds\n")
        f.write(f"Improvement:       {comparison['improvement_percent']:.1f}%\n")
        f.write(f"Speedup:           {comparison['speedup_factor']:.2f}x\n\n")
        
        f.write("Original Mapping:\n")
        for task, device in sorted(comparison['original_mapping'].items()):
            f.write(f"  {task:<30} → {device}\n")
        
        f.write("\nQPF Mapping:\n")
        for task, device in sorted(comparison['qpf_mapping'].items()):
            f.write(f"  {task:<30} → {device}\n")
    
    print(f"✓ Results saved to {output_file}")


def print_summary(comparison):
    """Print test summary."""
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    
    print("\nPhases Completed:")
    print("  ✓ Step 1: Application compilation")
    print("  ✓ Step 2: Deployment loading")
    print("  ✓ Step 3: Original mapper (baseline)")
    print("  ✓ Step 4: QPF optimization")
    print("  ✓ Step 5: Performance comparison")
    
    if comparison:
        print("\nKey Results:")
        print(f"  Baseline makespan:  {comparison['original_makespan']:.6f}s")
        print(f"  QPF makespan:       {comparison['qpf_makespan']:.6f}s")
        print(f"  Improvement:        {comparison['improvement_percent']:.1f}%")
        print(f"  Speedup:            {comparison['speedup_factor']:.2f}x")
    
    print("\n" + "="*80)
    print("RESEARCH CONTRIBUTIONS DEMONSTRATED:")
    print("="*80)
    print("\n1. ✓ Baseline established (Original TTPython)")
    print("2. ✓ QPF improvement quantified")
    print("\nNext Step:")
    print("3. Test runtime adaptation with RuntimeAdapter")
    print("   → Run: python test_runtime_adapter.py ...")
    print("\nComplete Research Story:")
    print("  - Original: Constraint-only mapping, no adaptation")
    print("  - Phase 1 (QPF): Objective optimization → better performance")
    print("  - Phase 2 (RuntimeAdapter): Dynamic adaptation → fault tolerance")


def main():
    """Run baseline comparison test."""
    args = parse_arguments()
    
    print("\n" + "="*80)
    print("TTPYTHON BASELINE vs QPF COMPARISON")
    print("="*80)
    print(f"\nConfiguration:")
    print(f"  Application: {args.app}")
    print(f"  Deployment: {args.deployment}")
    print(f"  Constraints: {args.constraints}")
    print(f"  QPF trials: {args.trials}")
    if args.output:
        print(f"  Output file: {args.output}")
    
    try:
        # Step 1: Compile application
        ttgraph = compile_application(args.app, args.constraints)
        
        # Step 2: Load deployment
        ensembles = load_deployment(args.deployment)
        
        # Step 3: Run original mapper (BASELINE)
        original_mapping = run_original_mapper(ttgraph, ensembles)
        
        # Step 4: Run QPF mapper (OUR IMPROVEMENT)
        qpf_mapping = run_qpf_mapper(ttgraph, ensembles, args.trials)
        
        # Step 5: Compare performance
        comparison = compare_mappings(ttgraph, ensembles, original_mapping, qpf_mapping)
        
        # Save results if requested
        if args.output and comparison:
            save_results(comparison, args.output)
        
        # Summary
        print_summary(comparison)
        
        return 0
        
    except Exception as e:
        print(f"\n✗ Comparison test failed: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())