# Copyright 2021 Carnegie Mellon University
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
MultiAppMapper - Orchestration wrapper for multi-application placement.

Provides a unified interface for multi-app coordination, wrapping:
- Conflict detection (ConflictGraph)
- Coordination algorithms (Coordinator subclasses)
- Result evaluation (ObjectiveCalculator)

Usage:
    mapper = MultiAppMapper(unified_graph)
    results = mapper.coordinate_all(strategy='greedy_priority')
    results = mapper.compare_strategies()
"""

from typing import Dict, List, Tuple
from .ConflictGraph import ConflictGraph
from .Coordinator import GreedyPriorityCoordinator
from .ObjectiveCalculator import ObjectiveCalculator
from . import DebugLogger

logger = DebugLogger.get_logger('MultiAppMapper')


class MultiAppMapper:
    """
    High-level orchestrator for multi-application placement.
    
    Provides simple interface to:
    - Run different coordination strategies
    - Compare results
    - Evaluate per-app and global metrics
    """
    
    def __init__(self, unified_graph):
        """
        Initialize multi-app mapper.
        
        :param unified_graph: UnifiedPlacementGraph with multiple applications
        """
        self.unified_graph = unified_graph
        self.conflict_graph = ConflictGraph(unified_graph)
        self.calc = ObjectiveCalculator()
        
        logger.info(f"MultiAppMapper initialized for {len(unified_graph.applications)} applications")
        logger.info(f"Conflict graph: {self.conflict_graph.summary()}")
    
    def coordinate(self, strategy='greedy_priority', **kwargs) -> Dict[str, Dict[str, str]]:
        """
        Perform multi-app coordination with greedy priority strategy.
        
        :param strategy: Must be 'greedy_priority' (other strategies removed)
        :param kwargs: Strategy-specific parameters (currently unused)
        :return: Multi-app mapping {app_id: {sq_name: device_name}}
        """
        if strategy != 'greedy_priority':
            raise ValueError(f"Only 'greedy_priority' strategy is supported. Got: {strategy}")
        
        logger.info(f"Running coordination strategy: {strategy}")
        
        coordinator = GreedyPriorityCoordinator(
            self.unified_graph, 
            self.conflict_graph
        )
        return coordinator.coordinate()
    
    def evaluate(self, multi_app_mapping: Dict[str, Dict[str, str]]) -> Dict:
        """
        Evaluate a multi-app mapping.
        
        Calculates per-app and global metrics.
        
        :param multi_app_mapping: {app_id: {sq_name: device_name}}
        :return: Evaluation results dict
        """
        results = {
            'per_app': {},
            'global': {}
        }
        
        total_makespan = 0.0
        total_energy = 0.0
        
        for app_id, mapping in multi_app_mapping.items():
            makespan = self.calc.calculate_makespan(mapping, self.unified_graph)
            energy = self.calc.calculate_energy(mapping, self.unified_graph)
            
            results['per_app'][app_id] = {
                'makespan': makespan,
                'energy': energy,
                'mapping': mapping
            }
            
            total_makespan += makespan
            total_energy += energy
        
        results['global'] = {
            'total_makespan': total_makespan,
            'total_energy': total_energy,
            'max_makespan': max(r['makespan'] for r in results['per_app'].values()),
            'num_apps': len(multi_app_mapping)
        }
        
        return results

    
    def get_device_utilization(self, multi_app_mapping: Dict[str, Dict[str, str]]) -> Dict:
        """
        Analyze device utilization across applications.
        
        :param multi_app_mapping: {app_id: {sq_name: device_name}}
        :return: Device utilization statistics
        """
        device_to_sqs = {}
        
        for app_id, mapping in multi_app_mapping.items():
            for sq_name, device in mapping.items():
                if device not in device_to_sqs:
                    device_to_sqs[device] = []
                device_to_sqs[device].append((app_id, sq_name))
        
        utilization = {
            'device_to_sqs': device_to_sqs,
            'load_per_device': {
                device: len(sqs) for device, sqs in device_to_sqs.items()
            },
            'total_devices_used': len(device_to_sqs),
            'max_load': max(len(sqs) for sqs in device_to_sqs.values()) if device_to_sqs else 0
        }
        
        return utilization
    
    def print_device_utilization(self, multi_app_mapping: Dict[str, Dict[str, str]]):
        """
        Print device utilization analysis.
        
        :param multi_app_mapping: {app_id: {sq_name: device_name}}
        """
        util = self.get_device_utilization(multi_app_mapping)
        
        print("\n" + "="*80)
        print("DEVICE UTILIZATION")
        print("="*80)
        
        print(f"\nTotal devices used: {util['total_devices_used']}")
        print(f"Max load on any device: {util['max_load']} SQs")
        
        print(f"\n{'Device':<25} {'SQs Assigned':<15} {'Applications':<40}")
        print("-"*80)
        
        for device, sqs in sorted(util['device_to_sqs'].items()):
            apps = set(app_id for app_id, _ in sqs)
            print(f"{device:<25} {len(sqs):<15} {', '.join(apps):<40}")
            for app_id, sq_name in sqs:
                print(f"  └─ {app_id}/{sq_name}")
        
        print("\n" + "="*80)