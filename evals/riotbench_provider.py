# Copyright 2025 TTPython Extensions - RIoTBench Data Provider
#
# Execution time profiles for RIoTBench micro-benchmarks based on
# "RIoTBench: A Real-time IoT Benchmark for Distributed Stream Processing"
# Shukla, Chaturvedi, Simmhan (2017)
#
# Throughput data from paper (Figure 5a) converted to execution times:
# - Fast tasks (ANN, BLF, RGF, ACC, DAC, KAL): ~68,000 msg/sec → ~0.015ms
# - Medium tasks (SML, INP, MLR, DTC): ~3,000-10,000 msg/sec → ~0.1-0.3ms
# - Slow tasks (XML): ~310 msg/sec → ~3.2ms

import random


# Device-specific scaling factors (relative to base edge device)
DEVICE_SCALING = {
    'raspberry_pi': 1.0,       # Base reference device
    'jetson_nano': 0.6,        # GPU acceleration for some tasks
    'edge_server': 0.3,        # More powerful edge
    'cloud_vm': 0.15,          # Cloud instance
    'server_x86': 0.1,         # High-performance server
}


# Base execution times in milliseconds (on raspberry_pi)
# Based on RIoTBench micro-benchmark throughput measurements
TASK_EXEC_TIMES_MS = {
    # Parse tasks
    'senml_parse': 0.15,       # SML - SenML parsing (JSON-based)
    'xml_parse': 3.2,          # XML - XML parsing (CPU intensive)
    'csv_to_senml': 0.2,       # C2S - CSV transformation
    
    # Filter tasks (very fast)
    'bloom_filter': 0.015,     # BLF - Probabilistic filter
    'range_filter': 0.015,     # RGF - Value-based filter
    
    # Statistical tasks
    'average': 0.02,           # AVG - Window average
    'accumulator': 0.015,      # ACC - Message accumulator
    'kalman_filter': 0.02,     # KAL - Kalman smoothing
    'distinct_count': 0.015,   # DAC - Approximate distinct count
    'second_order_moment': 0.1, # SOM - Statistical moment
    
    # Predictive tasks
    'decision_tree_classify': 0.25,   # DTC - Classification
    'decision_tree_train': 15.0,      # DTT - Model training (batch)
    'interpolation': 0.15,            # INP - Missing value interpolation
    'linear_regression': 0.3,         # MLR - Multi-variate regression
    'linear_regression_train': 20.0,  # MLT - Regression training (batch)
    'sliding_linear_reg': 0.5,        # SLR - Sliding window regression
    
    # IO tasks
    'azure_table_insert': 5.0,   # ATI - Cloud table insert
    'azure_table_range': 50.0,   # ATR - Cloud table scan (batch)
    'azure_blob_upload': 10.0,   # ABU - Blob upload
    'azure_blob_download': 8.0,  # ABD - Blob download
    'mqtt_publish': 0.5,         # MQP - MQTT publish
    'mqtt_subscribe': 0.3,       # MQS - MQTT subscribe
    
    # Visualization
    'plot': 2.0,                 # PLT - Multi-line plotting
    
    # Annotation
    'annotate': 0.02,            # ANN - Metadata annotation
    
    # Error/aggregation
    'error_estimate': 0.1,       # Error calculation
    'join': 0.05,                # Stream join
}


class RIoTBenchProvider:
    """Provider for RIoTBench task execution times and data generation."""
    
    def __init__(self, task_type, device_type='raspberry_pi', variance=0.1):
        """
        Initialize provider for a specific task type.
        
        Args:
            task_type: One of the task types from TASK_EXEC_TIMES_MS
            device_type: Device type for scaling
            variance: Random variance factor (0.0-1.0)
        """
        self.task_type = task_type
        self.device_type = device_type
        self.variance = variance
        self.base_exec_time = TASK_EXEC_TIMES_MS.get(task_type, 0.1)
        self.scale_factor = DEVICE_SCALING.get(device_type, 1.0)
        
    def get_execution_time(self, device_type=None):
        """Get execution time in ms for the task on given device."""
        if device_type is None:
            device_type = self.device_type
        scale = DEVICE_SCALING.get(device_type, 1.0)
        base_time = self.base_exec_time * scale
        
        # Add variance
        if self.variance > 0:
            variance_range = base_time * self.variance
            base_time += random.uniform(-variance_range, variance_range)
        
        return max(0.001, base_time)  # Minimum 1 microsecond
    
    def get_data(self):
        """Generate synthetic data for the task."""
        return {
            'timestamp': random.random() * 1000000,
            'sensor_id': f'sensor_{random.randint(1, 1000)}',
            'value': random.uniform(0, 100),
            'unit': random.choice(['celsius', 'percent', 'kwh', 'steps']),
        }


def get_task_provider(task_type, device_type='raspberry_pi', variance=0.1):
    """Factory function to create a RIoTBench task provider."""
    return RIoTBenchProvider(task_type, device_type, variance)


def get_timing_profile(profile_name='riotbench_edge'):
    """Get a complete timing profile for RIoTBench tasks."""
    
    profiles = {
        'riotbench_edge': {
            'base_device': 'raspberry_pi',
            # Parse times (ms)
            'senml_parse_ms': {'raspberry_pi': 0.15, 'jetson_nano': 0.09, 'edge_server': 0.045},
            'xml_parse_ms': {'raspberry_pi': 3.2, 'jetson_nano': 1.9, 'edge_server': 0.96},
            # Filter times (ms)
            'bloom_filter_ms': {'raspberry_pi': 0.015, 'jetson_nano': 0.009, 'edge_server': 0.0045},
            'range_filter_ms': {'raspberry_pi': 0.015, 'jetson_nano': 0.009, 'edge_server': 0.0045},
            # Statistical times (ms)
            'average_ms': {'raspberry_pi': 0.02, 'jetson_nano': 0.012, 'edge_server': 0.006},
            'kalman_filter_ms': {'raspberry_pi': 0.02, 'jetson_nano': 0.012, 'edge_server': 0.006},
            'sliding_lin_reg_ms': {'raspberry_pi': 0.5, 'jetson_nano': 0.3, 'edge_server': 0.15},
            # Predictive times (ms)
            'interpolation_ms': {'raspberry_pi': 0.15, 'jetson_nano': 0.09, 'edge_server': 0.045},
            'decision_tree_ms': {'raspberry_pi': 0.25, 'jetson_nano': 0.15, 'edge_server': 0.075},
            'linear_reg_ms': {'raspberry_pi': 0.3, 'jetson_nano': 0.18, 'edge_server': 0.09},
            # Training times (ms) - batch operations
            'dt_train_ms': {'raspberry_pi': 15.0, 'jetson_nano': 9.0, 'edge_server': 4.5},
            'lr_train_ms': {'raspberry_pi': 20.0, 'jetson_nano': 12.0, 'edge_server': 6.0},
            # IO times (ms)
            'table_insert_ms': {'raspberry_pi': 5.0, 'jetson_nano': 5.0, 'edge_server': 3.0},
            'table_range_ms': {'raspberry_pi': 50.0, 'jetson_nano': 50.0, 'edge_server': 30.0},
            'blob_upload_ms': {'raspberry_pi': 10.0, 'jetson_nano': 10.0, 'edge_server': 6.0},
            'mqtt_publish_ms': {'raspberry_pi': 0.5, 'jetson_nano': 0.5, 'edge_server': 0.3},
            # Visualization times (ms)
            'plot_ms': {'raspberry_pi': 2.0, 'jetson_nano': 1.2, 'edge_server': 0.6},
            # Other times (ms)
            'annotate_ms': {'raspberry_pi': 0.02, 'jetson_nano': 0.012, 'edge_server': 0.006},
            'error_estimate_ms': {'raspberry_pi': 0.1, 'jetson_nano': 0.06, 'edge_server': 0.03},
        },
        
        'riotbench_cloud': {
            'base_device': 'cloud_vm',
            # All times scaled for cloud VMs (faster)
            'senml_parse_ms': {'cloud_vm': 0.02, 'server_x86': 0.015},
            'xml_parse_ms': {'cloud_vm': 0.48, 'server_x86': 0.32},
            'bloom_filter_ms': {'cloud_vm': 0.002, 'server_x86': 0.0015},
            'range_filter_ms': {'cloud_vm': 0.002, 'server_x86': 0.0015},
            'average_ms': {'cloud_vm': 0.003, 'server_x86': 0.002},
            'kalman_filter_ms': {'cloud_vm': 0.003, 'server_x86': 0.002},
            'sliding_lin_reg_ms': {'cloud_vm': 0.075, 'server_x86': 0.05},
            'interpolation_ms': {'cloud_vm': 0.02, 'server_x86': 0.015},
            'decision_tree_ms': {'cloud_vm': 0.04, 'server_x86': 0.025},
            'linear_reg_ms': {'cloud_vm': 0.045, 'server_x86': 0.03},
            'dt_train_ms': {'cloud_vm': 2.25, 'server_x86': 1.5},
            'lr_train_ms': {'cloud_vm': 3.0, 'server_x86': 2.0},
            'table_insert_ms': {'cloud_vm': 2.0, 'server_x86': 1.5},
            'table_range_ms': {'cloud_vm': 20.0, 'server_x86': 15.0},
            'blob_upload_ms': {'cloud_vm': 4.0, 'server_x86': 3.0},
            'mqtt_publish_ms': {'cloud_vm': 0.2, 'server_x86': 0.15},
            'plot_ms': {'cloud_vm': 0.3, 'server_x86': 0.2},
            'annotate_ms': {'cloud_vm': 0.003, 'server_x86': 0.002},
            'error_estimate_ms': {'cloud_vm': 0.015, 'server_x86': 0.01},
        },
    }
    
    return profiles.get(profile_name, profiles['riotbench_edge'])


# Stream data generators for different workloads
class SenMLDataGenerator:
    """Generate synthetic SenML-format IoT sensor data."""
    
    def __init__(self, workload_type='CITY'):
        """
        Initialize generator for specific workload type.
        
        workload_type: CITY, TAXI, GRID, or FIT
        """
        self.workload_type = workload_type
        self.msg_count = 0
        
        # Workload characteristics from paper (Table 2)
        self.workload_configs = {
            'CITY': {
                'sensors': 183405,
                'peak_rate': 5000,  # msg/sec
                'fields': ['temperature', 'humidity', 'pollution', 'noise'],
            },
            'TAXI': {
                'sensors': 13586,
                'peak_rate': 500,
                'fields': ['latitude', 'longitude', 'speed', 'occupancy'],
            },
            'GRID': {
                'sensors': 3629428,
                'peak_rate': 10000,
                'fields': ['power', 'voltage', 'current', 'frequency'],
            },
            'FIT': {
                'sensors': 10,
                'peak_rate': 1000,
                'fields': ['heart_rate', 'steps', 'calories', 'activity'],
            },
        }
        
        self.config = self.workload_configs.get(workload_type, self.workload_configs['CITY'])
        
    def generate_message(self):
        """Generate a single SenML-format message."""
        self.msg_count += 1
        sensor_id = random.randint(1, self.config['sensors'])
        field = random.choice(self.config['fields'])
        
        return {
            'bn': f'urn:dev:{self.workload_type.lower()}:{sensor_id}',
            'bt': self.msg_count * 1000,  # Base time in ms
            'e': [
                {
                    'n': field,
                    'v': random.uniform(0, 100),
                    'u': self._get_unit(field),
                    't': 0,
                }
            ]
        }
    
    def _get_unit(self, field):
        """Get appropriate unit for field type."""
        units = {
            'temperature': 'Cel',
            'humidity': '%RH',
            'pollution': 'ppm',
            'noise': 'dB',
            'latitude': 'lat',
            'longitude': 'lon',
            'speed': 'km/h',
            'occupancy': 'bool',
            'power': 'kW',
            'voltage': 'V',
            'current': 'A',
            'frequency': 'Hz',
            'heart_rate': 'bpm',
            'steps': 'count',
            'calories': 'kcal',
            'activity': 'class',
        }
        return units.get(field, 'unit')


def get_senml_generator(workload_type='CITY'):
    """Factory function to create a SenML data generator."""
    return SenMLDataGenerator(workload_type)