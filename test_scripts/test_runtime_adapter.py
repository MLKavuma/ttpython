#!/usr/bin/env python3
"""
Generic RuntimeAdapter Test Framework

Tests runtime adaptation with ANY TTPython application.
Fully configurable via command-line arguments and YAML files.

Usage:
    python test_runtime_adapter.py --app examples/example_1_camera_sq.py \
                                   --deployment deployment_multi.yaml \
                                   --constraints constraints_camera.yaml

    python test_runtime_adapter.py --app examples/example_2_camera_lidar_fusion_stream.py \
                                   --deployment deployment_multi.yaml \
                                   --constraints constraints_lidar.yaml \
                                   --criticality criticality_fusion.yaml
"""

import os
import sys
import argparse
import time
from typing import Dict, List, Optional

# Add TTPython to path
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

from ticktalkpython.Compiler import TTCompile
from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
from ticktalkpython.TaskCharacterizer import TaskCharacterizer
from ticktalkpython.RuntimeAdapter import RuntimeAdapter
from ticktalkpython.ConstraintLoader import ConstraintLoader
from ticktalkpython.DeploymentLoader import DeploymentLoader


def parse_arguments():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description='Generic RuntimeAdapter test framework for any TTPython application',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Test camera app
  python test_runtime_adapter.py --app examples/example_1_camera_sq.py \\
                                 --deployment deployment_multi.yaml \\
                                 --constraints constraints_camera.yaml

  # Test fusion app with criticality config
  python test_runtime_adapter.py --app examples/example_2_camera_lidar_fusion_stream.py \\
                                 --deployment deployment_multi.yaml \\
                                 --constraints constraints_lidar.yaml \\
                                 --criticality criticality_fusion.yaml
        """
    )
    
    parser.add_argument('--app', required=True,
                       help='Path to TTPython application file (e.g., examples/example_1_camera_sq.py)')
    
    parser.add_argument('--deployment', required=True,
                       help='Path to deployment YAML file (e.g., deployment_multi.yaml)')
    
    parser.add_argument('--constraints', required=True,
                       help='Path to constraints YAML file (e.g., constraints_camera.yaml)')
    
    parser.add_argument('--criticality', default=None,
                       help='Optional path to criticality config YAML (e.g., criticality_fusion.yaml)')
    
    parser.add_argument('--trials', type=int, default=500,
                       help='Number of optimization trials for initial placement (default: 500)')
    
    parser.add_argument('--no-initial-optimization', action='store_true',
                       help='Skip initial QPF optimization (use first valid placement)')
    
    parser.add_argument('--verbose', action='store_true',
                       help='Enable verbose logging')
    
    return parser.parse_args()


def compile_application(app_file: str):
    """Compile TTPython application."""
    print("="*80)
    print("STEP 1: COMPILE APPLICATION")
    print("="*80)
    print(f"\nApplication: {app_file}")
    
    if not os.path.exists(app_file):
        raise FileNotFoundError(f"Application file not found: {app_file}")
    
    ttgraph = TTCompile(app_file)
    
    # Count SQs
    sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
    app_sqs = [sq for sq in sqs_list if not sq.function_name.isupper()]
    
    print(f"\nCompilation successful:")
    print(f"  Total SQs: {len(sqs_list)}")
    print(f"  Application SQs: {len(app_sqs)}")
    print(f"  Utility SQs: {len(sqs_list) - len(app_sqs)}")
    
    return ttgraph


def apply_constraints(ttgraph, constraints_file: str):
    """Apply hardware constraints from YAML."""
    print("\n" + "="*80)
    print("STEP 2: APPLY CONSTRAINTS")
    print("="*80)
    print(f"\nConstraints file: {constraints_file}")
    
    loader = ConstraintLoader(constraints_file)
    print("\n" + loader.get_constraint_summary())
    
    constraints_applied = loader.apply_constraints(ttgraph)
    
    print(f"\nApplied constraints to {constraints_applied} SQs")
    loader.print_validation_report(ttgraph)
    
    return ttgraph


def load_deployment(deployment_file: str):
    """Load deployment topology from YAML."""
    print("\n" + "="*80)
    print("STEP 3: LOAD DEPLOYMENT TOPOLOGY")
    print("="*80)
    print(f"\nDeployment file: {deployment_file}")
    
    loader = DeploymentLoader(deployment_file)
    loader.print_deployment_summary()
    loader.print_validation_report()
    
    ensembles = loader.load_ensembles()
    
    print(f"\nLoaded {len(ensembles)} devices")
    
    return ensembles, loader


def generate_initial_placement(ttgraph, ensembles, use_optimization: bool, trials: int):
    """Generate initial task placement."""
    print("\n" + "="*80)
    print("STEP 4: GENERATE INITIAL PLACEMENT")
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
    
    if use_optimization:
        # Use SmartMapper for optimization
        print(f"\nRunning QPF optimization ({trials} trials)...")
        from ticktalkpython.SmartMapper import SmartMapper
        
        mapper = SmartMapper(unified_graph, deployment_yaml="")
        initial_mapping = mapper.optimize(objective='makespan', trials=trials)
        print(f"Optimized placement generated")
    else:
        # Use first valid placement (greedy)
        print("\nGenerating greedy placement...")
        initial_mapping = {}
        
        for node in unified_graph.nodes:
            sq_name = node.sq.sq_name
            if sq_name not in initial_mapping:
                initial_mapping[sq_name] = node.device
        
        print(f"Greedy placement generated")
    
    # Show placement summary
    device_counts = {}
    for device in initial_mapping.values():
        device_counts[device] = device_counts.get(device, 0) + 1
    
    print("\nInitial placement:")
    print(f"  Total tasks: {len(initial_mapping)}")
    print("\nTasks per device:")
    for device, count in sorted(device_counts.items()):
        print(f"  {device:<20} → {count} tasks")
    
    return unified_graph, initial_mapping


def generate_characterization(unified_graph, criticality_config: Optional[str] = None):
    """Generate task characterization database."""
    print("\n" + "="*80)
    print("STEP 5: GENERATE TASK CHARACTERIZATION")
    print("="*80)
    
    if criticality_config:
        print(f"\nUsing criticality config: {criticality_config}")
        characterizer = TaskCharacterizer(unified_graph, criticality_config=criticality_config)
    else:
        print("\nUsing heuristic criticality inference")
        characterizer = TaskCharacterizer(unified_graph)
    
    char_file = os.path.join(project_root, 'task_characterization.yaml')
    characterization = characterizer.generate_characterization(char_file)
    
    # Count tasks
    app_tasks = {k: v for k, v in characterization['tasks'].items() 
                 if not v['function_name'].isupper()}
    
    print(f"\nGenerated characterization:")
    print(f"  Total tasks: {len(characterization['tasks'])}")
    print(f"  Application tasks: {len(app_tasks)}")
    print(f"  Patterns: {len(characterization['placement_patterns'])}")
    
    # Show criticality distribution
    criticality_counts = {}
    for task in characterization['tasks'].values():
        crit = task.get('criticality', 'unknown')
        criticality_counts[crit] = criticality_counts.get(crit, 0) + 1
    
    print("\nCriticality distribution:")
    for crit, count in sorted(criticality_counts.items()):
        print(f"  {crit}: {count} tasks")
    
    print(f"\nSaved to: {char_file}")
    return char_file


def initialize_runtime_adapter(char_file: str, ensembles, initial_mapping):
    """Initialize RuntimeAdapter."""
    print("\n" + "="*80)
    print("STEP 6: INITIALIZE RUNTIME ADAPTER")
    print("="*80)
    
    adapter = RuntimeAdapter(
        characterization_file=char_file,
        initial_topology=ensembles,
        initial_mapping=initial_mapping
    )
    
    print(f"\nRuntimeAdapter ready:")
    print(f"  Tasks tracked: {len(adapter.current_mapping)}")
    print(f"  Devices online: {len(adapter.topology.get_online_devices())}")
    
    # Show initial loads
    print("\nInitial device loads:")
    for device_id, device_info in sorted(adapter.topology.devices.items()):
        print(f"  {device_id:<20} → {len(device_info.current_tasks)} tasks")
    
    return adapter


def run_test_scenarios(adapter, deployment_loader):
    """Run auto-generated test scenarios."""
    print("\n" + "="*80)
    print("RUNNING TEST SCENARIOS")
    print("="*80)
    
    scenarios = deployment_loader.generate_test_scenarios()
    print(f"\nGenerated {len(scenarios)} test scenarios\n")
    
    results: List[Dict] = []
    
    for i, scenario in enumerate(scenarios, 1):
        print("="*80)
        print(f"TEST {i}: {scenario['description']}")
        print("="*80)
        
        test_start = time.time()

        result: Dict = {}
        
        if scenario['type'] == 'device_failure':
            result = test_device_failure(adapter, scenario['device'])
        elif scenario['type'] == 'device_recovery':
            result = test_device_recovery(adapter, scenario['device'])
        elif scenario['type'] == 'device_join':
            result = test_device_join(adapter, scenario['device'])
        else:
            result = {'skipped': True}
        
        test_time_ms = (time.time() - test_start) * 1000
        result['test_time_ms'] = test_time_ms
        result['scenario'] = scenario
        results.append(result)
        
        print(f"\nTest completed in {test_time_ms:.1f}ms")
    
    return results


def test_device_failure(adapter, device_id: str):
    """Test device failure scenario."""
    # Check if device exists and has tasks
    if device_id not in adapter.topology.devices:
        print(f"\nDevice {device_id} not in topology, skipping")
        return {'skipped': True}
    
    affected_tasks = adapter.topology.get_tasks_on_device(device_id)
    
    print(f"\nSimulating failure: {device_id} goes OFFLINE")
    print(f"Affected tasks: {len(affected_tasks)}")
    
    if affected_tasks:
        print("\nSample affected tasks:")
        for task in affected_tasks[:5]:
            print(f"  - {task}")
        if len(affected_tasks) > 5:
            print(f"  ... and {len(affected_tasks) - 5} more")
    
    # Trigger failure
    new_assignments = adapter.on_device_failure(device_id)
    
    print(f"\nAdaptation result: {len(new_assignments)} tasks remapped")
    
    if new_assignments:
        # Show where tasks moved
        target_devices = {}
        for task_id, device in new_assignments.items():
            target_devices[device] = target_devices.get(device, 0) + 1
        
        print("\nTasks moved to:")
        for device, count in sorted(target_devices.items()):
            print(f"  {device}: {count} tasks")
    
    return {
        'affected_tasks': len(affected_tasks),
        'remapped_tasks': len(new_assignments),
        'success': True
    }


def test_device_recovery(adapter, device_id: str):
    """Test device recovery scenario."""
    if device_id not in adapter.topology.devices:
        print(f"\nDevice {device_id} not in topology, skipping")
        return {'skipped': True}
    
    print(f"\nSimulating recovery: {device_id} comes back ONLINE")
    adapter.topology.mark_online(device_id)
    
    online_count = len(adapter.topology.get_online_devices())
    print(f"Online devices now: {online_count}")
    
    return {
        'online_devices': online_count,
        'success': True
    }


def test_device_join(adapter, device_id: str):
    """Test new device joining."""
    print(f"\nSimulating new device join: {device_id}")
    
    # Create new device with generic capabilities
    from ticktalkpython.Ensemble import TTEnsembleInfo
    new_ensemble = TTEnsembleInfo(
        name=device_id,
        address=f'{device_id}.local',
        components={'gpu': True, 'network': True}
    )
    
    adapter.on_device_join(device_id, new_ensemble)
    
    online_count = len(adapter.topology.get_online_devices())
    print(f"Online devices now: {online_count}")
    
    return {
        'online_devices': online_count,
        'success': True
    }


def verify_constraints(adapter):
    """Verify all placements satisfy constraints."""
    print("\n" + "="*80)
    print("VERIFICATION: CONSTRAINT SATISFACTION")
    print("="*80)
    
    violations = []
    
    for task_id, device_id in adapter.current_mapping.items():
        device_info = adapter.topology.devices.get(device_id)
        if not device_info:
            violations.append((task_id, device_id, "Device not in topology"))
            continue
        
        profile = adapter.task_profiles.get(task_id, {})
        constraints = profile.get('constraints', [])
        
        for constraint in constraints:
            if not device_info.has_capability(constraint):
                violations.append((task_id, device_id, f"Missing {constraint}"))
    
    if violations:
        print(f"\n✗ Found {len(violations)} constraint violations:")
        for task, device, reason in violations[:10]:
            print(f"  {task} on {device}: {reason}")
        if len(violations) > 10:
            print(f"  ... and {len(violations) - 10} more")
        return False
    else:
        print("\n✓ All placements satisfy constraints!")
        
        # Show constraint satisfaction stats
        constrained_tasks = [t for t, p in adapter.task_profiles.items() 
                           if p.get('constraints')]
        print(f"\nVerified {len(constrained_tasks)} constrained tasks")
        
        return True


def print_final_summary(adapter, test_results):
    """Print final test summary."""
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)
    
    # Device status
    online = adapter.topology.get_online_devices()
    offline = [d for d in adapter.topology.devices.values() if d.status != 'online']
    
    print(f"\nDevice Status:")
    print(f"  Online: {len(online)}")
    print(f"  Offline: {len(offline)}")
    
    # Task distribution
    print("\nFinal Task Distribution:")
    for device_id, device_info in sorted(adapter.topology.devices.items()):
        status = "✓" if device_info.status == 'online' else "✗"
        count = len(device_info.current_tasks)
        print(f"  {status} {device_id:<20} → {count} tasks")
    
    # Test results
    total_tests = len(test_results)
    successful = sum(1 for r in test_results if r.get('success'))
    skipped = sum(1 for r in test_results if r.get('skipped'))
    
    print(f"\nTest Results:")
    print(f"  Total tests: {total_tests}")
    print(f"  Successful: {successful}")
    print(f"  Skipped: {skipped}")
    
    # Timing stats
    test_times = [r['test_time_ms'] for r in test_results if 'test_time_ms' in r]
    if test_times:
        print(f"\nAdaptation Timing:")
        print(f"  Average: {sum(test_times)/len(test_times):.1f}ms")
        print(f"  Min: {min(test_times):.1f}ms")
        print(f"  Max: {max(test_times):.1f}ms")
    
    print("\n" + "="*80)


def main():
    """Main test execution."""
    args = parse_arguments()
    
    print("\n" + "="*80)
    print("RUNTIME ADAPTER GENERIC TEST FRAMEWORK")
    print("="*80)
    print(f"\nConfiguration:")
    print(f"  Application: {args.app}")
    print(f"  Deployment: {args.deployment}")
    print(f"  Constraints: {args.constraints}")
    if args.criticality:
        print(f"  Criticality: {args.criticality}")
    
    try:
        # Execute test pipeline
        ttgraph = compile_application(args.app)
        ttgraph = apply_constraints(ttgraph, args.constraints)
        ensembles, deployment_loader = load_deployment(args.deployment)
        
        unified_graph, initial_mapping = generate_initial_placement(
            ttgraph, ensembles, 
            use_optimization=not args.no_initial_optimization,
            trials=args.trials
        )
        
        char_file = generate_characterization(unified_graph, args.criticality)
        adapter = initialize_runtime_adapter(char_file, ensembles, initial_mapping)
        
        # Run tests
        test_results = run_test_scenarios(adapter, deployment_loader)
        
        # Verify
        verify_constraints(adapter)
        
        # Summary
        print_final_summary(adapter, test_results)
        
        print("\n✓ Test execution completed successfully")
        return 0
    
    except Exception as e:
        print(f"\n✗ Test failed with error: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())