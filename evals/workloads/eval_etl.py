from ticktalkpython.SQ import STREAMify, SQify, GRAPHify
from ticktalkpython.Clock import TTClock
from ticktalkpython.Instructions import *

@STREAMify
def senml_spout(trigger, workload_type):
    import sys, os, time
    global sq_state
    if sq_state.get('generator', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_senml_generator
        sq_state['generator'] = get_senml_generator(workload_type)
        sq_state['msg_id'] = 0
    sq_state['msg_id'] += 1
    message = sq_state['generator'].generate_message()
    message['msgid'] = sq_state['msg_id']
    return [message, time.time()]

@SQify
def senml_parse(raw_data):
    import sys, os, time
    global sq_state
    message = raw_data[0]
    arrival_time = raw_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('senml_parse')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    parsed = {
        'msgid': message.get('msgid', 0),
        'sensor_id': message.get('bn', 'unknown'),
        'base_time': message.get('bt', 0),
        'base_unit': message.get('bu', ''),
        'readings': message.get('e', []),
        'obs_type': message.get('obs_type', 'sensor'),
    }
    return [parsed, arrival_time, time.time()]

@SQify
def range_filter(parsed_data):
    import sys, os, time
    global sq_state
    parsed = parsed_data[0]
    arrival_time = parsed_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('range_filter')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['min_val'] = 0
        sq_state['max_val'] = 100
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    filtered_readings = []
    for reading in parsed.get('readings', []):
        value = reading.get('v', 0)
        if sq_state['min_val'] <= value <= sq_state['max_val']:
            filtered_readings.append(reading)
    filtered = parsed.copy()
    filtered['readings'] = filtered_readings
    filtered['filtered_count'] = len(parsed.get('readings', [])) - len(filtered_readings)
    return [filtered, arrival_time, time.time()]

@SQify
def bloom_filter(filtered_data):
    import sys, os, time, hashlib
    global sq_state
    data = filtered_data[0]
    arrival_time = filtered_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('bloom_filter')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['bitmap_size'] = 10000
        sq_state['bitmap'] = [False] * sq_state['bitmap_size']
        for i in range(1000):
            h = int(hashlib.md5(('sensor_' + str(i)).encode()).hexdigest(), 16) % sq_state['bitmap_size']
            sq_state['bitmap'][h] = True
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    sensor_id = data.get('sensor_id', '')
    h = int(hashlib.md5(sensor_id.encode()).hexdigest(), 16) % sq_state['bitmap_size']
    is_valid = sq_state['bitmap'][h]
    data['bloom_valid'] = is_valid
    return [data, arrival_time, time.time()]

@SQify
def interpolation(bloom_data):
    import sys, os, time
    global sq_state
    data = bloom_data[0]
    arrival_time = bloom_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('interpolation')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['last_values'] = {}
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    sensor_id = data.get('sensor_id', 'unknown')
    readings = data.get('readings', [])
    for reading in readings:
        field_name = reading.get('n', 'value')
        if reading.get('v') is None:
            key = sensor_id + '_' + field_name
            reading['v'] = sq_state['last_values'].get(key, 0.0)
            reading['interpolated'] = True
        else:
            key = sensor_id + '_' + field_name
            sq_state['last_values'][key] = reading['v']
    data['readings'] = readings
    return [data, arrival_time, time.time()]

@SQify
def join_bolt(interp_data):
    import sys, os, time
    global sq_state
    data = interp_data[0]
    arrival_time = interp_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('join')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['join_buffer'] = {}
        sq_state['join_count'] = 0
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    msg_id = data.get('msgid', 0)
    sq_state['join_count'] += 1
    joined = {
        'msgid': msg_id,
        'sensor_id': data.get('sensor_id'),
        'readings': data.get('readings', []),
        'join_timestamp': time.time(),
        'join_sequence': sq_state['join_count'],
    }
    return [joined, arrival_time, time.time()]

@SQify
def annotation(joined_data):
    import sys, os, time
    global sq_state
    data = joined_data[0]
    arrival_time = joined_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('annotation')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['metadata'] = {
            'location': 'datacenter_1',
            'region': 'us-west',
            'pipeline': 'etl_v1',
        }
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    data['annotations'] = {
        'processed_at': time.time(),
        'location': sq_state['metadata']['location'],
        'region': sq_state['metadata']['region'],
        'pipeline': sq_state['metadata']['pipeline'],
    }
    return [data, arrival_time, time.time()]

@SQify
def csv_to_senml(annotated_data):
    import sys, os, time, json
    global sq_state
    data = annotated_data[0]
    arrival_time = annotated_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('csv_to_senml')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    senml_output = {
        'bn': data.get('sensor_id', 'unknown'),
        'bt': data.get('base_time', 0),
        'e': data.get('readings', []),
        'meta': data.get('annotations', {}),
    }
    data['senml_output'] = senml_output
    data['senml_json'] = json.dumps(senml_output)
    return [data, arrival_time, time.time()]

@SQify
def mqtt_publish(senml_data):
    import sys, os, time
    global sq_state
    data = senml_data[0]
    arrival_time = senml_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('mqtt_publish')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['publish_count'] = 0
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    sq_state['publish_count'] += 1
    data['mqtt_msg_id'] = sq_state['publish_count']
    data['mqtt_published'] = True
    return [data, arrival_time, time.time()]

@SQify
def etl_sink(mqtt_data):
    import os, time
    data = mqtt_data[0]
    arrival_time = mqtt_data[1]
    completion_time = time.time()
    outfile = os.environ.get('TTPYTHON_OUTPUT_FILE', '/tmp/eval_etl_output.txt')
    latency_ms = (completion_time - arrival_time) * 1000
    with open(outfile, 'a') as f:
        f.write(str(data.get('msgid', 'N/A')) + '\n')
    print('ETL done, latency=' + str(latency_ms) + 'ms')
    return 1

@GRAPHify
def eval_etl(trigger):
    A_1 = 1
    with TTClock.root() as root_clock:
        start_time = READ_TTCLOCK(trigger, TTClock=root_clock)
        N = 100
        stop_time = start_time + (1000000 * N)
        sampling_time = VALUES_TO_TTTIME(start_time, stop_time)
        sample_window = COPY_TTTIME(A_1, sampling_time)
        with TTConstraint(name="edge0"):
            workload = 'TAXI'
            raw = senml_spout(sample_window, workload, TTClock=root_clock, TTPeriod=1000000, TTPhase=0, TTDataIntervalWidth=500000)
            parsed = senml_parse(raw)
        with TTConstraint(name="edge1"):
            filtered = range_filter(parsed)
            bloomed = bloom_filter(filtered)
            interped = interpolation(bloomed)
        with TTConstraint(name="fog"):
            joined = join_bolt(interped)
            annotated = annotation(joined)
            converted = csv_to_senml(annotated)
        with TTConstraint(name="cloud"):
            published = mqtt_publish(converted)
            result = etl_sink(published)
