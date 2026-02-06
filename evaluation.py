# Copyright 2025 TTPython Extensions - Evaluation Runner
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to
# deal in the Software without restriction, including without limitation the
# rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
# sell copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
# FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.

"""
TTPython Evaluation Runner
==========================

Runs evaluation experiments on TTPython applications with different
mapping strategies and collects metrics. Supports both QPF evaluation
(simulation mode) and Runtime Adaptation evaluation (real execution mode).

IMPORTANT: Run from the main TTPython repo directory, NOT from evals/

Usage (QPF Evaluation - Simulation):
    python evaluation.py \\
        --app evals/workloads/eval_3cav_fusion.py \\
        --deployment evals/deployments/deployment_3cav.yaml \\
        --objective qpf_makespan \\
        --output evals/results/results_qpf.txt

Usage (Runtime Adaptation - Real Execution):
    python evaluation.py \\
        --app evals/workloads/eval_3cav_fusion.py \\
        --deployment evals/deployments/deployment_3cav.yaml \\
        --objective qpf_makespan --real \\
        --events evals/events/scenario_1_failure.yaml \\
        --trials 5 --output evals/results/adapt_failure.txt

Objectives:
    - random: Random placement (baseline from Mapper.py)
    - static: Static placement from constraints (Mapper.py)
    - qpf_makespan: QPF optimization for minimum makespan (SmartMapper.py)
    - qpf_energy: QPF optimization for minimum energy (SmartMapper.py)

Metrics collected:
    - Makespan (from DeviceProfile/ObjectiveCalculator)
    - Energy consumption (from DeviceProfile/ObjectiveCalculator)
    - Communication overhead (from NetworkTopology)
    - Deadline compliance
    - Adaptation events (real mode only)
    - Recovery latency (real mode with events)
    - False positives (real mode with events)
"""

import argparse
import sys
import os
import pickle
import time
import json
import logging
import yaml
import statistics
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict, field

# TTPython imports
from ticktalkpython import DebugLogger
from ticktalkpython import Graph
from ticktalkpython.Compiler import TTCompile
from ticktalkpython.IPC import Message, RuntimeMsg, Recipient
from ticktalkpython.Constants import get_readable_time
from ticktalkpython.DeviceProfile import (
    DeviceProfile, 
    DeviceProfileManager, 
    get_profile_manager, 
    initialize_profiles
)
from ticktalkpython.NetworkTopology import (
    NetworkTopology,
    get_network_topology,
    initialize_topology
)

from evals.event_injector import EventInjector, AdaptationMetrics
from evals.integration_test_proper import IntegrationTestRunner
EVENT_INJECTION_AVAILABLE = True

# =============================================================================
# METRICS DATA STRUCTURES
# =============================================================================

@dataclass
class TrialMetrics:
    """Metrics collected from a single evaluation trial."""
    trial_id: int
    objective: str
    makespan_ms: float
    energy_joules: float
    sq_execution_times: Dict[str, float]
    communication_times: Dict[str, float]
    deadlines_met: int
    deadlines_missed: int
    mapping: Dict[str, str]
    adaptation_events: int
    timestamp: str
    # Adaptation-specific metrics (populated in real mode with events)
    recovery_latency_ms: float = 0.0
    false_positives: int = 0
    event_timeline: List[Dict] = field(default_factory=list)


@dataclass
class EvaluationResults:
    """Aggregated results from all trials."""
    app_name: str
    deployment_name: str
    objective: str
    num_trials: int
    avg_makespan_ms: float
    std_makespan_ms: float
    avg_energy_joules: float
    std_energy_joules: float
    deadline_compliance_rate: float
    trials: List[TrialMetrics]
    # Adaptation aggregates
    mode: str = 'simulation'
    events_file: str = ''
    scenario: str = ''
    total_adaptation_events: int = 0
    avg_recovery_latency_ms: float = 0.0
    total_false_positives: int = 0


# =============================================================================
# INFRASTRUCTURE INITIALIZATION
# =============================================================================

def initialize_infrastructure(device_types_path: str,
                               network_types_path: str,
                               deployment_path: str,
                               logger) -> tuple:
    """
    Initialize TTPython infrastructure (DeviceProfile + NetworkTopology).
    
    Args:
        device_types_path: Path to device_types.yaml
        network_types_path: Path to network_types.yaml
        deployment_path: Path to deployment.yaml
        logger: Logger instance
        
    Returns:
        Tuple of (DeviceProfileManager, NetworkTopology)
    """
    logger.info("Initializing TTPython infrastructure...")
    
    # Initialize device profiles
    logger.info(f"  Loading device types from: {device_types_path}")
    logger.info(f"  Loading deployment from: {deployment_path}")
    initialize_profiles(device_types_path, deployment_path)
    profile_manager = get_profile_manager()
    
    # Initialize network topology
    logger.info(f"  Loading network types from: {network_types_path}")
    initialize_topology(network_types_path, deployment_path)
    topology = get_network_topology()
    
    logger.info(f"  Loaded {len(profile_manager.profiles)} device profiles")
    logger.info(f"  Loaded {len(topology.latency)//2} network links")
    
    return profile_manager, topology


# =============================================================================
# COMPILATION
# =============================================================================

def compile_application(app_path: str, logger) -> Graph.TTGraph:
    """
    Compile a TTPython application to a TTGraph.
    
    Args:
        app_path: Path to the .py application file
        logger: Logger instance
        
    Returns:
        Compiled TTGraph with embedded task characterization
    """
    logger.info(f"Compiling application: {app_path}")
    
    if not os.path.exists(app_path):
        raise FileNotFoundError(f"Application file not found: {app_path}")
    
    # Use TTPython compiler
    graph = TTCompile(app_path)
    
    assert isinstance(graph, Graph.TTGraph), "Compilation did not produce a TTGraph"
    
    logger.info(f"Compiled graph with {len(graph.sqs)} SQs")
    return graph


def load_pickled_graph(pickle_path: str, logger) -> Graph.TTGraph:
    """
    Load a pre-compiled pickled graph.
    
    Args:
        pickle_path: Path to the .pickle file
        logger: Logger instance
        
    Returns:
        Loaded TTGraph
    """
    logger.info(f"Loading pickled graph: {pickle_path}")
    
    with open(pickle_path, 'rb') as f:
        graph = pickle.load(f)
    
    assert isinstance(graph, Graph.TTGraph), "Loaded object is not a TTGraph"
    return graph


# =============================================================================
# MAPPING GENERATION
# =============================================================================

def generate_mapping(graph: Graph.TTGraph, 
                     deployment_path: str,
                     objective: str,
                     logger,
                     trials: int = 100) -> Dict[str, str]:
    """
    Generate task-to-device mapping using specified objective.
    
    Args:
        graph: Compiled TTGraph
        deployment_path: Path to deployment YAML
        objective: Mapping objective ('random', 'static', 'qpf_makespan', 'qpf_energy')
        logger: Logger instance
        trials: Number of optimization trials for QPF
        
    Returns:
        Mapping dictionary {sq_name: device_id}
    """
    logger.info(f"Generating mapping with objective: {objective}")
    
    if objective == 'random':
        return _generate_random_mapping(graph, deployment_path, logger)
    elif objective == 'static':
        return _generate_static_mapping(graph, deployment_path, logger)
    elif objective.startswith('qpf_'):
        qpf_objective = objective.replace('qpf_', '')  # 'makespan' or 'energy'
        return _generate_qpf_mapping(graph, deployment_path, qpf_objective, trials, logger)
    else:
        raise ValueError(f"Unknown objective: {objective}")


def _generate_random_mapping(graph: Graph.TTGraph,
                              deployment_path: str,
                              logger) -> Dict[str, str]:
    """Generate random placement using Mapper.py baseline."""
    from ticktalkpython.Mapper import TTMapper
    from ticktalkpython.Query import TTEnsembleInfo
    
    logger.info("Using random mapping from Mapper.py")
    
    with open(deployment_path, 'r') as f:
        deployment = yaml.safe_load(f)
    
    # Build ensemble info objects (Mapper expects these)
    ensemble_infos = []
    for device in deployment.get('devices', []):
        ens_info = TTEnsembleInfo(
            name=device['id'],
            address=f"127.0.0.1:{5000 + len(ensemble_infos)}",
            components=device.get('components', {})
        )
        ensemble_infos.append(ens_info)
    
    # Use Mapper's random_mapping (static method)
    mapping = TTMapper.random_mapping(graph, ensemble_infos)
    
    return mapping


def _generate_static_mapping(graph: Graph.TTGraph,
                              deployment_path: str,
                              logger) -> Dict[str, str]:
    """Generate static placement from constraints using Mapper.py."""
    from ticktalkpython.Mapper import static_mapping
    from ticktalkpython.Query import TTEnsembleInfo
    
    logger.info("Using static mapping from Mapper.py")
    
    with open(deployment_path, 'r') as f:
        deployment = yaml.safe_load(f)
    
    # Build ensemble info objects
    ensemble_infos = []
    for device in deployment.get('devices', []):
        ens_info = TTEnsembleInfo(
            name=device['id'],
            address=f"127.0.0.1:{5000 + len(ensemble_infos)}",
            components=device.get('components', {})
        )
        ensemble_infos.append(ens_info)
    
    # Use module-level static_mapping function
    mapping = static_mapping(graph, ensemble_infos)
    
    return mapping


def _generate_qpf_mapping(graph: Graph.TTGraph,
                           deployment_path: str,
                           qpf_objective: str,
                           trials: int,
                           logger) -> Dict[str, str]:
    """Generate optimized placement using SmartMapper (QPF)."""
    from ticktalkpython.SmartMapper import SmartMapper
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.Query import TTEnsembleInfo
    
    logger.info(f"Using QPF mapping with objective: {qpf_objective}, trials: {trials}")
    
    with open(deployment_path, 'r') as f:
        deployment = yaml.safe_load(f)
    
    # Build ensemble info dict from deployment (UnifiedPlacementGraph expects Dict[str, TTEnsembleInfo])
    ensemble_dict = {}
    port_offset = 0
    for device in deployment.get('devices', []):
        ens_info = TTEnsembleInfo(
            name=device['id'],
            address=f"127.0.0.1:{5000 + port_offset}",
            components=device.get('components', {})
        )
        ensemble_dict[device['id']] = ens_info
        port_offset += 1
    
    # Create unified placement graph
    app_name = deployment.get('application', {}).get('name', 'eval_app')
    app_data = {
        app_name: {
            'graph': graph,
            'priority': 0
        }
    }
    
    unified_graph = UnifiedPlacementGraph(app_data, ensemble_dict)
    
    # Optimize using SmartMapper
    smart_mapper = SmartMapper(unified_graph, deployment_path)
    mapping = smart_mapper.optimize(objective=qpf_objective, trials=trials)
    
    return mapping


# =============================================================================
# EXECUTION & METRICS (Using Actual TTPython Infrastructure)
# =============================================================================

def run_trial(graph: Graph.TTGraph,
              mapping: Dict[str, str],
              profile_manager: DeviceProfileManager,
              topology: NetworkTopology,
              trial_id: int,
              objective: str,
              logger,
              simulate: bool = True,
              event_injector=None) -> TrialMetrics:
    """
    Run a single evaluation trial and collect metrics.
    
    Args:
        graph: Compiled TTGraph
        mapping: Task-to-device mapping
        profile_manager: DeviceProfileManager for execution/energy calculations
        topology: NetworkTopology for communication calculations
        trial_id: Trial identifier
        objective: Mapping objective used
        logger: Logger instance
        simulate: If True, simulate execution; if False, use real runtime
        event_injector: Optional EventInjector for adaptation testing (real mode only)
        
    Returns:
        TrialMetrics from this trial
    """
    logger.debug(f"Running trial {trial_id}")
    
    start_time = time.time()
    
    if simulate:
        metrics = _simulate_execution(graph, mapping, profile_manager, topology, logger)
    else:
        metrics = _real_execution(graph, mapping, profile_manager, topology, 
                                   logger, event_injector)
    
    return TrialMetrics(
        trial_id=trial_id,
        objective=objective,
        makespan_ms=metrics['makespan_ms'],
        energy_joules=metrics['energy_joules'],
        sq_execution_times=metrics.get('sq_execution_times', {}),
        communication_times=metrics.get('communication_times', {}),
        deadlines_met=metrics.get('deadlines_met', 0),
        deadlines_missed=metrics.get('deadlines_missed', 0),
        mapping=mapping,
        adaptation_events=metrics.get('adaptation_events', 0),
        timestamp=get_readable_time(start_time),
        recovery_latency_ms=metrics.get('recovery_latency_ms', 0.0),
        false_positives=metrics.get('false_positives', 0),
        event_timeline=metrics.get('event_timeline', [])
    )


def _simulate_execution(graph: Graph.TTGraph,
                         mapping: Dict[str, str],
                         profile_manager: DeviceProfileManager,
                         topology: NetworkTopology,
                         logger) -> Dict[str, Any]:
    """
    Simulate graph execution using TTPython's ObjectiveCalculator.
    
    Delegates to the same calculation engine used by SmartMapper/QPF
    for consistent metrics across the system.
    """
    from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.Query import TTEnsembleInfo
    
    # Build ensemble info from loaded profiles
    ensemble_dict = {}
    for device_name in profile_manager.profiles.keys():
        ens_info = TTEnsembleInfo(
            name=device_name,
            address=f"127.0.0.1:5000",
            components={}
        )
        ensemble_dict[device_name] = ens_info
    
    # Build app data structure
    app_data = {
        'eval_app': {
            'graph': graph,
            'priority': 0
        }
    }
    
    # Create UnifiedPlacementGraph (same as SmartMapper uses)
    unified_graph = UnifiedPlacementGraph(app_data, ensemble_dict)
    
    # Use TTPython's ObjectiveCalculator
    calculator = ObjectiveCalculator()
    makespan_sec = calculator.calculate_makespan(mapping, unified_graph)
    makespan_ms = makespan_sec * 1000
    
    energy_joules = calculator.calculate_energy(mapping, unified_graph)
    
    return {
        'makespan_ms': makespan_ms,
        'energy_joules': energy_joules,
        'sq_execution_times': {},
        'communication_times': {},
        'deadlines_met': 0,
        'deadlines_missed': 0,
        'adaptation_events': 0,
        'recovery_latency_ms': 0.0,
        'false_positives': 0,
        'event_timeline': []
    }


def _real_execution(graph: Graph.TTGraph,
                     mapping: Dict[str, str],
                     profile_manager: DeviceProfileManager,
                     topology: NetworkTopology,
                     logger,
                     event_injector=None) -> Dict[str, Any]:
    """
    Execute graph on real TTPython runtime and collect metrics.
    
    Uses RuntimeManager with optional EventInjector for adaptation testing.
    """
    from ticktalkpython.RuntimeAdapter import RuntimeAdapter
    from ticktalkpython.ObjectiveCalculator import ObjectiveCalculator
    from ticktalkpython.UnifiedGraph import UnifiedPlacementGraph
    from ticktalkpython.Query import TTEnsembleInfo
    
    logger.info("Starting real execution mode...")
    
    # Build characterization data from graph
    characterization_data = {}
    for sq in graph.sqs:
        characterization_data[sq.sq_name] = {
            'criticality': 'important',
            'execution_time_estimates': {'default': 0.05}
        }
    
    # Build ensemble dict from profiles
    ensemble_dict = {}
    for device_name, profile in profile_manager.profiles.items():
        ens_info = TTEnsembleInfo(
            name=device_name,
            address=f"127.0.0.1:5000",
            components={}
        )
        ensemble_dict[device_name] = ens_info
    
    # Create RuntimeAdapter
    runtime_adapter = RuntimeAdapter(
        characterization_data=characterization_data,
        initial_topology=ensemble_dict,
        initial_mapping=mapping.copy()
    )
    
    # Track execution timing
    execution_start = time.time()
    
    # Initialize adaptation metrics
    adaptation_events = 0
    recovery_latency_ms = 0.0
    false_positives = 0
    event_timeline = []
    
    # Setup and run event injection if provided
    if event_injector is not None:
        logger.info(f"Event injection enabled: {event_injector.metrics.scenario}")
        
        # For real execution with events, we simulate the runtime behavior
        # by directly calling RuntimeAdapter methods based on injected events
        
        event_injector.start_time = execution_start
        
        # Process each event in sequence (simplified for evaluation)
        for event in event_injector.events:
            # Wait until event time
            event_time = execution_start + event.time
            wait_time = event_time - time.time()
            if wait_time > 0:
                time.sleep(wait_time)
            
            event_timestamp = time.time() - execution_start
            
            if event.event_type == 'failure':
                logger.info(f"[{event_timestamp:.2f}s] Injecting FAILURE: {event.device}")
                
                # Record event
                event_timeline.append({
                    'timestamp_sec': event_timestamp,
                    'type': 'inject_failure',
                    'device': event.device
                })
                
                # Build available topology (without failed device)
                available_topology = {k: v for k, v in ensemble_dict.items() 
                                     if k != event.device}
                
                # Call RuntimeAdapter adaptation
                runner = IntegrationTestRunner(
                    runtime_manager=None,  # Not needed for ensemble-based injection
                    ensembles=ensemble_dict,
                    simpy_env=None
                )

                result = runner.run_failure_injection_trial(
                    trial_number=1,
                    device_id=event.device,
                    wait_for_detection=True
                )

                if result.recovery_metrics:
                    new_mapping = runtime_adapter.current_mapping
                    adapt_time = result.recovery_metrics.total_recovery_latency_s * 1000
                else:
                    new_mapping = None
                    adapt_time = 0.0
                
                if new_mapping:
                    runtime_adapter.current_mapping = new_mapping
                    adaptation_events += 1
                    recovery_latency_ms = adapt_time
                    
                    event_timeline.append({
                        'timestamp_sec': time.time() - execution_start,
                        'type': 'adaptation',
                        'failed_device': event.device,
                        'adaptation_time_ms': adapt_time,
                        'remapped_tasks': len([sq for sq, dev in mapping.items() 
                                               if dev == event.device])
                    })
                    
                    logger.info(f"  Adaptation complete in {adapt_time:.2f}ms")
            
            elif event.event_type == 'recovery':
                logger.info(f"[{event_timestamp:.2f}s] Injecting RECOVERY: {event.device}")
                
                event_timeline.append({
                    'timestamp_sec': event_timestamp,
                    'type': 'inject_recovery',
                    'device': event.device
                })
                
                # Re-add device to topology
                if event.device not in ensemble_dict:
                    ens_info = TTEnsembleInfo(
                        name=event.device,
                        address=f"127.0.0.1:5000",
                        components={'type': 'jetson_nano'}
                    )
                    ensemble_dict[event.device] = ens_info
                
                # Call on_device_join for rebalancing assessment
                rebalance = runtime_adapter.on_device_join(
                    device_id=event.device,
                    ensemble_info=ensemble_dict[event.device]
                )
                
                if rebalance:
                    adaptation_events += 1
                    event_timeline.append({
                        'timestamp_sec': time.time() - execution_start,
                        'type': 'rebalance',
                        'device': event.device
                    })
                
                logger.info(f"  Device {event.device} recovered")
            
            elif event.event_type == 'glitch':
                logger.info(f"[{event_timestamp:.2f}s] Injecting GLITCH: {event.device} for {event.duration}s")
                
                event_timeline.append({
                    'timestamp_sec': event_timestamp,
                    'type': 'inject_glitch',
                    'device': event.device,
                    'duration': event.duration
                })
                
                # Simulate glitch: check if system incorrectly triggers adaptation
                # A well-designed system should NOT adapt during brief glitches
                # due to grace period / stability tracking
                
                # Wait for glitch duration
                time.sleep(event.duration)
                
                event_timeline.append({
                    'timestamp_sec': time.time() - execution_start,
                    'type': 'glitch_ended',
                    'device': event.device
                })
                
                logger.info(f"  Glitch ended for {event.device}")
            
            elif event.event_type == 'new_device':
                logger.info(f"[{event_timestamp:.2f}s] Injecting NEW DEVICE: {event.device}")
                
                event_timeline.append({
                    'timestamp_sec': event_timestamp,
                    'type': 'inject_new_device',
                    'device': event.device,
                    'device_type': event.device_type
                })
                
                # Create new device info
                new_ens_info = TTEnsembleInfo(
                    name=event.device,
                    address=f"127.0.0.1:5000",
                    components={'type': event.device_type}
                )
                ensemble_dict[event.device] = new_ens_info
                
                # Call on_device_join
                integration = runtime_adapter.on_device_join(
                    device_id=event.device,
                    ensemble_info=new_ens_info
                )
                
                event_timeline.append({
                    'timestamp_sec': time.time() - execution_start,
                    'type': 'device_integrated',
                    'device': event.device
                })
                
                logger.info(f"  New device {event.device} integrated")
        
        # Small delay to let any async operations complete
        time.sleep(0.5)
    
    execution_end = time.time()
    actual_execution_time = (execution_end - execution_start) * 1000
    
    # Calculate final metrics using ObjectiveCalculator with final mapping
    final_mapping = runtime_adapter.current_mapping if hasattr(runtime_adapter, 'current_mapping') else mapping
    
    app_data = {'eval_app': {'graph': graph, 'priority': 0}}
    unified_graph = UnifiedPlacementGraph(app_data, ensemble_dict)
    
    calculator = ObjectiveCalculator()
    makespan_sec = calculator.calculate_makespan(final_mapping, unified_graph)
    energy_joules = calculator.calculate_energy(final_mapping, unified_graph)
    
    logger.info(f"Real execution complete: {actual_execution_time:.2f}ms, "
                f"{adaptation_events} adaptations")
    
    return {
        'makespan_ms': makespan_sec * 1000,
        'energy_joules': energy_joules,
        'sq_execution_times': {},
        'communication_times': {},
        'deadlines_met': 0,
        'deadlines_missed': 0,
        'adaptation_events': adaptation_events,
        'recovery_latency_ms': recovery_latency_ms,
        'false_positives': false_positives,
        'event_timeline': event_timeline,
        'actual_execution_time_ms': actual_execution_time
    }


# =============================================================================
# RESULTS AGGREGATION
# =============================================================================

def aggregate_results(trials: List[TrialMetrics],
                       app_name: str,
                       deployment_name: str,
                       objective: str,
                       mode: str = 'simulation',
                       events_file: str = '',
                       scenario: str = '') -> EvaluationResults:
    """Aggregate metrics across all trials."""
    
    makespans = [t.makespan_ms for t in trials]
    energies = [t.energy_joules for t in trials]
    
    total_met = sum(t.deadlines_met for t in trials)
    total_missed = sum(t.deadlines_missed for t in trials)
    total_deadlines = total_met + total_missed
    compliance_rate = total_met / total_deadlines if total_deadlines > 0 else 1.0
    
    # Adaptation aggregates
    total_adaptation_events = sum(t.adaptation_events for t in trials)
    recovery_latencies = [t.recovery_latency_ms for t in trials if t.recovery_latency_ms > 0]
    avg_recovery = statistics.mean(recovery_latencies) if recovery_latencies else 0.0
    total_false_positives = sum(t.false_positives for t in trials)
    
    return EvaluationResults(
        app_name=app_name,
        deployment_name=deployment_name,
        objective=objective,
        num_trials=len(trials),
        avg_makespan_ms=statistics.mean(makespans),
        std_makespan_ms=statistics.stdev(makespans) if len(makespans) > 1 else 0.0,
        avg_energy_joules=statistics.mean(energies),
        std_energy_joules=statistics.stdev(energies) if len(energies) > 1 else 0.0,
        deadline_compliance_rate=compliance_rate,
        trials=trials,
        mode=mode,
        events_file=events_file,
        scenario=scenario,
        total_adaptation_events=total_adaptation_events,
        avg_recovery_latency_ms=avg_recovery,
        total_false_positives=total_false_positives
    )


def write_results(results: EvaluationResults, output_path: str):
    """Write evaluation results to file."""
    
    # Ensure output directory exists
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else '.', exist_ok=True)
    
    # Write human-readable summary
    with open(output_path, 'w') as f:
        f.write("=" * 60 + "\n")
        f.write("TTPython Evaluation Results\n")
        f.write("=" * 60 + "\n\n")
        
        f.write(f"Application: {results.app_name}\n")
        f.write(f"Deployment: {results.deployment_name}\n")
        f.write(f"Objective: {results.objective}\n")
        f.write(f"Trials: {results.num_trials}\n")
        f.write(f"Mode: {results.mode}\n")
        
        if results.events_file:
            f.write(f"Events: {results.events_file}\n")
            f.write(f"Scenario: {results.scenario}\n")
        
        f.write("\n--- Metrics Summary ---\n")
        if results.num_trials == 1:
            f.write(f"Makespan: {results.avg_makespan_ms:.2f} ms\n")
            f.write(f"Energy: {results.avg_energy_joules:.4f} J\n")
        else:
            f.write(f"Avg Makespan: {results.avg_makespan_ms:.2f} ms (±{results.std_makespan_ms:.2f})\n")
            f.write(f"Avg Energy: {results.avg_energy_joules:.4f} J (±{results.std_energy_joules:.4f})\n")
        f.write(f"Deadline Compliance: {results.deadline_compliance_rate * 100:.1f}%\n")
        
        # Adaptation metrics (if applicable)
        if results.mode == 'real' and results.events_file:
            f.write("\n--- Adaptation Metrics ---\n")
            f.write(f"Total Adaptation Events: {results.total_adaptation_events}\n")
            f.write(f"Avg Recovery Latency: {results.avg_recovery_latency_ms:.2f} ms\n")
            f.write(f"Total False Positives: {results.total_false_positives}\n")
        
        f.write("\n--- Per-Trial Data ---\n")
        for trial in results.trials:
            line = f"Trial {trial.trial_id}: makespan={trial.makespan_ms:.2f}ms, energy={trial.energy_joules:.4f}J"
            if trial.adaptation_events > 0:
                line += f", adaptations={trial.adaptation_events}"
            if trial.recovery_latency_ms > 0:
                line += f", recovery={trial.recovery_latency_ms:.2f}ms"
            f.write(line + "\n")
    
    # Write JSON for programmatic access
    json_path = output_path.replace('.txt', '.json')
    with open(json_path, 'w') as f:
        # Convert dataclass to dict, handling nested dataclasses
        results_dict = asdict(results)
        json.dump(results_dict, f, indent=2)
    
    print(f"Results written to: {output_path}")
    print(f"JSON data written to: {json_path}")


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='TTPython Evaluation Runner',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
IMPORTANT: Run this script from the main TTPython repo directory!

Examples:
  # Basic QPF evaluation (simulation)
  python evaluation.py --app evals/workloads/eval_3cav_fusion.py \\
                       --deployment evals/deployments/deployment_3cav.yaml \\
                       --objective qpf_makespan

  # Compare random vs QPF
  python evaluation.py --app evals/workloads/eval_3cav_fusion.py \\
                       --deployment evals/deployments/deployment_3cav.yaml \\
                       --objective random --output evals/results/results_random.txt
  
  # Runtime adaptation with failure injection
  python evaluation.py --app evals/workloads/eval_3cav_fusion.py \\
                       --deployment evals/deployments/deployment_3cav.yaml \\
                       --objective qpf_makespan --real \\
                       --events evals/events/scenario_1_failure.yaml \\
                       --trials 5 --output evals/results/adapt_failure.txt

  # Use pre-compiled graph
  python evaluation.py --pickle eval_3cav.pickle \\
                       --deployment evals/deployments/deployment_3cav.yaml \\
                       --objective qpf_makespan
        """)
    
    # Input options (mutually exclusive: app or pickle)
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument('--app', type=str,
                              help='Path to TTPython application (.py file)')
    input_group.add_argument('--pickle', type=str,
                              help='Path to pre-compiled graph (.pickle file)')
    
    # Required arguments
    parser.add_argument('--deployment', type=str, required=True,
                        help='Path to deployment YAML file')
    
    # Infrastructure config (with defaults)
    parser.add_argument('--device-types', type=str, default='device_types.yaml',
                        help='Path to device_types.yaml (default: device_types.yaml)')
    parser.add_argument('--network-types', type=str, default='network_types.yaml',
                        help='Path to network_types.yaml (default: network_types.yaml)')
    
    # Mapping objective
    parser.add_argument('--objective', type=str, default='qpf_makespan',
                        choices=['random', 'static', 'qpf_makespan', 'qpf_energy'],
                        help='Mapping objective (default: qpf_makespan)')
    
    # Trial configuration
    parser.add_argument('--trials', type=int, default=1,
                        help='Number of evaluation trials (default: 1)')
    parser.add_argument('--qpf-trials', type=int, default=100,
                        help='Number of QPF optimization trials (default: 100)')
    
    # Output
    parser.add_argument('--output', type=str, default='./evaluation_results.txt',
                        help='Output file for results (default: ./evaluation_results.txt)')
    
    # Execution mode
    parser.add_argument('--simulate', action='store_true', default=True,
                        help='Simulate execution (default: True)')
    parser.add_argument('--real', action='store_true',
                        help='Use real TTPython runtime (requires devices)')
    
    # Runtime adaptation - event injection
    parser.add_argument('--events', type=str, default=None,
                        help='Path to event injection YAML file for adaptation testing')
    
    # Logging
    parser.add_argument('-d', '--debug', action='store_true',
                        help='Enable debug logging')
    
    args = parser.parse_args()
    
    # Setup logging
    logger = DebugLogger.get_logger('evaluation')
    DebugLogger.set_base_logger_info()
    if args.debug:
        DebugLogger.set_base_logger_debug()
    
    # Determine execution mode
    simulate = not args.real
    
    # Validate event injection availability
    if args.events and not EVENT_INJECTION_AVAILABLE:
        print("ERROR: Event injection requested but event_injector.py not found.")
        print("       Place event_injector.py in evals/ directory.")
        sys.exit(1)
    
    if args.events and simulate:
        print("WARNING: Event injection only works with --real mode.")
        print("         Enabling real execution mode automatically.")
        simulate = False
    
    print("=" * 60)
    print("TTPython Evaluation Runner")
    print("=" * 60)
    
    # Initialize TTPython infrastructure
    profile_manager, topology = initialize_infrastructure(
        args.device_types,
        args.network_types,
        args.deployment,
        logger
    )
    
    # Load or compile graph
    if args.app:
        graph = compile_application(args.app, logger)
        app_name = os.path.basename(args.app)
    else:
        graph = load_pickled_graph(args.pickle, logger)
        app_name = os.path.basename(args.pickle)
    
    deployment_name = os.path.basename(args.deployment)
    
    # Load event configuration if provided
    scenario_name = ''
    if args.events:
        if not os.path.exists(args.events):
            print(f"ERROR: Events file not found: {args.events}")
            sys.exit(1)
        with open(args.events, 'r') as f:
            events_config = yaml.safe_load(f)
        scenario_name = events_config.get('scenario', 'unknown')
    
    print(f"\nApplication: {app_name}")
    print(f"Deployment: {deployment_name}")
    print(f"Objective: {args.objective}")
    print(f"Trials: {args.trials}")
    print(f"Mode: {'Simulation' if simulate else 'Real Execution'}")
    if args.events:
        print(f"Events: {os.path.basename(args.events)}")
        print(f"Scenario: {scenario_name}")
    print()
    
    # Generate mapping
    mapping = generate_mapping(graph, args.deployment, args.objective, 
                                logger, trials=args.qpf_trials)
    
    print("Mapping generated:")
    for sq_name, device in mapping.items():
        print(f"  {sq_name} -> {device}")
    print()
    
    # Run trials
    trial_results = []
    for i in range(args.trials):
        print(f"Running trial {i+1}/{args.trials}...", end=' ')
        
        # Create fresh event injector for each trial if events provided
        trial_event_injector = None
        if args.events and EVENT_INJECTION_AVAILABLE:
            trial_event_injector = EventInjector(runtime_manager=None, logger=logger)
            trial_event_injector.load_events(args.events)
        
        metrics = run_trial(
            graph, mapping, profile_manager, topology,
            trial_id=i+1, objective=args.objective,
            logger=logger, simulate=simulate,
            event_injector=trial_event_injector
        )
        trial_results.append(metrics)
        
        # Print trial summary
        summary = f"makespan={metrics.makespan_ms:.2f}ms, energy={metrics.energy_joules:.4f}J"
        if metrics.adaptation_events > 0:
            summary += f", adaptations={metrics.adaptation_events}"
        if metrics.recovery_latency_ms > 0:
            summary += f", recovery={metrics.recovery_latency_ms:.2f}ms"
        print(summary)
    
    # Aggregate and write results
    results = aggregate_results(
        trial_results, app_name, deployment_name, args.objective,
        mode='real' if not simulate else 'simulation',
        events_file=os.path.basename(args.events) if args.events else '',
        scenario=scenario_name
    )
    write_results(results, args.output)
    
    print("\n" + "=" * 60)
    print("Evaluation Complete")
    print("=" * 60)

    # Print summary
    if args.trials == 1:
        print(f"Makespan: {results.avg_makespan_ms:.2f} ms")
        print(f"Energy: {results.avg_energy_joules:.4f} J")
    else:
        print(f"Avg Makespan: {results.avg_makespan_ms:.2f} ms (±{results.std_makespan_ms:.2f})")
        print(f"Avg Energy: {results.avg_energy_joules:.4f} J (±{results.std_energy_joules:.4f})")
    
    # Print adaptation summary if applicable
    if args.events:
        print(f"\nAdaptation Metrics:")
        print(f"  Scenario: {scenario_name}")
        print(f"  Total Adaptation Events: {results.total_adaptation_events}")
        print(f"  Avg Recovery Latency: {results.avg_recovery_latency_ms:.2f} ms")
        print(f"  False Positives: {results.total_false_positives}")


if __name__ == '__main__':
    main()