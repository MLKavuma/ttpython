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

'''
ObjectiveCalculator - Calculate objective function values for placement mappings.

Implementation:
- calculate_makespan(): Total execution time using critical path with device queuing
- calculate_energy(): Total energy consumption (execution + communication)

These functions enable quantitative evaluation of placement quality.
'''

from typing import Dict, List, Set, Tuple
from collections import defaultdict, deque
import networkx as nx
from . import DebugLogger

logger = DebugLogger.get_logger('ObjectiveCalculator')


class ObjectiveCalculator:
    """
    Calculate objective function values for application placements.
    
    Given a placement mapping (which device each SQ is assigned to) and the
    unified placement graph, calculate quantitative metrics like makespan
    and energy consumption.
    """
    
    # Default data size for communication (1KB)
    ESTIMATED_DATA_SIZE = 1024
    
    def calculate_makespan(self, mapping: Dict[str, str], unified_graph) -> float:
        """
        Calculate makespan using critical path analysis with device queuing.
    
        :param mapping: Dict mapping SQ names to device names
        :param unified_graph: UnifiedPlacementGraph
        :return: Makespan in seconds
        """
        if not mapping:
            return 0.0
    
        logger.debug(f"Calculating makespan for {len(mapping)} SQs")
    
        # Get application - handle both dict and object formats
        app_id = next(iter(unified_graph.applications.keys()))
        app_data = unified_graph.applications[app_id]
    
        # Extract the actual graph regardless of storage format
        if isinstance(app_data, dict):
            ttgraph = app_data['graph']
        else:
            ttgraph = app_data.graph
    
        # Build networkx graph from TTGraph
        import networkx as nx
        G = nx.DiGraph()
    
        # Handle sqs being either list or dict
        sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
    
        # Add SQ nodes
        for sq in sqs_list:
            G.add_node(sq.sq_name, sq=sq)
    
        # Add edges based on SQ connections (ipps → opps)
        ipp_to_sq = ttgraph.get_ipp_to_sq_dict()
        for sq in sqs_list:
            for opp in sq.opps:
                data_name = opp.data_name
                if data_name in ipp_to_sq:
                    for dest_sq, port_num in ipp_to_sq[data_name]:
                        G.add_edge(sq.sq_name, dest_sq.sq_name)
    
        # Track device availability (device queuing)
        device_available_time = defaultdict(float)
        finish_time = {}
    
        # Process SQs in topological order
        topo_order = list(nx.topological_sort(G))
    
        for sq_name in topo_order:
            sq = G.nodes[sq_name]['sq']
            target_device = mapping.get(sq_name, 'default')  # ← FIXED: Use sq_name
        
            # Wait for predecessors + data transfers
            ready_time = 0.0
            for pred_name in G.predecessors(sq_name):
                pred_sq = G.nodes[pred_name]['sq']
                pred_finish = finish_time[pred_name]
                pred_device = mapping.get(pred_name, 'default')  # ← FIXED: Use pred_name
            
                if pred_device != target_device:
                    comm_time = self._get_communication_time(
                        pred_device, target_device, self.ESTIMATED_DATA_SIZE
                    )
                    ready_time = max(ready_time, pred_finish + comm_time)
                else:
                    ready_time = max(ready_time, pred_finish)
        
            # Device queuing
            start_time = max(ready_time, device_available_time[target_device])
        
            # Execute
            exec_time = self._get_execution_time(sq, target_device)
            finish_time[sq_name] = start_time + exec_time
        
            # Update device availability
            device_available_time[target_device] = finish_time[sq_name]
        
            logger.debug(f"  {sq_name} @ {target_device}: "
                        f"ready={ready_time:.4f}s, start={start_time:.4f}s, "
                        f"finish={finish_time[sq_name]:.4f}s")
    
        makespan = max(finish_time.values()) if finish_time else 0.0
        logger.info(f"Calculated makespan: {makespan:.6f} seconds")
    
        return makespan
    
    def _get_execution_time(self, sq, device: str) -> float:
        """
        Get execution time for SQ on specified device.
        
        :param sq: SQ object with execution_time_estimates
        :param device: Target device name
        :return: Execution time in seconds
        """
        if hasattr(sq, 'execution_time_estimates'):
            # Try device-specific, then default, then fallback
            return sq.execution_time_estimates.get(
                device, 
                sq.execution_time_estimates.get('default', 0.001)
            )
        
        logger.warning(f"SQ {sq.sq_name} missing execution_time_estimates, using 1ms")
        return 0.001  # 1ms fallback
    
    def _get_communication_time(self, src_device: str, dst_device: str, 
                                data_size: int) -> float:
        """
        Calculate communication time between two devices.
        
        Uses NetworkTopology for realistic latency/bandwidth modeling.
        
        :param src_device: Source device name
        :param dst_device: Destination device name
        :param data_size: Data size in bytes
        :return: Communication time in seconds
        """
        if src_device == dst_device:
            # Same device - no network communication
            return 0.0
        
        # Use NetworkTopology for realistic delays
        try:
            from .NetworkTopology import get_network_topology
            topology = get_network_topology()
            
            # Calculate: latency + (data_size / bandwidth)
            transfer_time = topology.calculate_transfer_time(
                src_device, dst_device, data_size
            )
            
            return transfer_time
            
        except Exception as e:
            # Fallback if topology not available
            logger.debug(f"NetworkTopology not available, using fixed delay: {e}")
            return 0.005  # 5ms fixed delay
    
    def calculate_energy(self, mapping: Dict[str, str], unified_graph) -> float:
        """
        Calculate total energy consumption for a placement.
    
        Energy = Execution Energy + Communication Energy
    
        :param mapping: Dict mapping SQ names to device names
        :param unified_graph: UnifiedPlacementGraph
        :return: Total energy in joules
        """
        if not mapping:
            return 0.0
    
        logger.debug(f"Calculating energy for mapping with {len(mapping)} SQs")
    
        # Get application
        app_id = next(iter(unified_graph.applications.keys()))
        app_data = unified_graph.applications[app_id]
    
        # Extract graph
        if isinstance(app_data, dict):
            ttgraph = app_data['graph']
        else:
            ttgraph = app_data.graph
    
        # Handle sqs being list or dict
        sqs_list = ttgraph.sqs if isinstance(ttgraph.sqs, list) else list(ttgraph.sqs.values())
    
        total_energy = 0.0
    
        # 1. Execution Energy
        for sq in sqs_list:
            sq_name = sq.sq_name
            if sq_name not in mapping:
                continue
        
            device = mapping[sq_name]
        
            # Get execution energy for this SQ on this device
            if hasattr(sq, 'energy_cost_estimates'):
                energy = sq.energy_cost_estimates.get(device, 
                        sq.energy_cost_estimates.get('default', 0.0))
                total_energy += energy
                logger.debug(f"  {sq_name} @ {device}: {energy:.6f}J")
    
        # 2. Communication Energy
        comm_energy = 0.0
        ipp_to_sq = ttgraph.get_ipp_to_sq_dict()
    
        for sq in sqs_list:
            src_device = mapping.get(sq.sq_name, 'default')
        
            for opp in sq.opps:
                data_name = opp.data_name
                if data_name not in ipp_to_sq:
                    continue
            
                for dest_sq, port_num in ipp_to_sq[data_name]:
                    dst_device = mapping.get(dest_sq.sq_name, 'default')
                
                    # Only count cross-device communication
                    if src_device != dst_device:
                        # Calculate communication energy
                        comm_time = self._get_communication_time(
                            src_device, dst_device, self.ESTIMATED_DATA_SIZE
                        )
                    
                        # Energy = (power_tx + power_rx) × time
                        try:
                            from .DeviceProfile import get_profile_manager
                            pm = get_profile_manager()
                        
                            src_profile = pm.profiles.get(src_device)
                            dst_profile = pm.profiles.get(dst_device)
                        
                            if src_profile and dst_profile:
                                power_total = (src_profile.power_transmit + 
                                            dst_profile.power_receive)
                                edge_energy = power_total * comm_time
                                comm_energy += edge_energy
                            else:
                                # Fallback: 1mJ per transfer
                                comm_energy += 0.001
                        except:
                            # Fallback: 1mJ per transfer
                            comm_energy += 0.001
    
        total_energy += comm_energy
    
        logger.info(f"Calculated energy: {total_energy:.6f} joules "
                f"(exec: {total_energy - comm_energy:.6f}J, comm: {comm_energy:.6f}J)")
    
        return total_energy
    
    def calculate_deadline_slack(self, mapping: Dict[str, str], unified_graph,
                                  deadline: float) -> float:
        """
        Calculate margin before deadline (slack).
        
        Positive slack means completion before deadline (safe).
        Negative slack means deadline miss.
        
        :param mapping: Dict mapping SQ unique_ids to device names
        :param unified_graph: UnifiedPlacementGraph
        :param deadline: Deadline in seconds
        :return: Slack in seconds (deadline - makespan)
        """
        makespan = self.calculate_makespan(mapping, unified_graph)
        slack = deadline - makespan
        
        if slack >= 0:
            logger.info(f"Deadline slack: +{slack:.6f}s "
                       f"(SAFE - completes {slack:.6f}s before deadline)")
        else:
            logger.warning(f"Deadline slack: {slack:.6f}s "
                          f"(MISS - exceeds deadline by {-slack:.6f}s)")
        
        return slack