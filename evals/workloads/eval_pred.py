from ticktalkpython.SQ import STREAMify, SQify, GRAPHify
from ticktalkpython.Clock import TTClock
from ticktalkpython.Instructions import *

@STREAMify
def pred_data_spout(trigger, workload_type):
    import sys, os, time
    global sq_state
    if sq_state.get('generator', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_senml_generator
        sq_state['generator'] = get_senml_generator(workload_type)
    message = sq_state['generator'].generate_message()
    return [message, time.time()]

@STREAMify
def mqtt_subscribe_spout(trigger, analytic_type):
    import sys, os, time
    global sq_state
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('mqtt_subscribe')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['update_count'] = 0
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    sq_state['update_count'] += 1
    notification = {
        'analytic_type': analytic_type,
        'version': sq_state['update_count'],
        'blob_url': 'https://storage.example.com/models/' + analytic_type + '_v' + str(sq_state['update_count']) + '.pkl',
        'timestamp': time.time(),
    }
    return [notification, time.time()]

@SQify
def blob_download(mqtt_notification):
    import sys, os, time, random
    global sq_state
    notification = mqtt_notification[0]
    arrival_time = mqtt_notification[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('azure_blob_download')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    analytic_type = notification.get('analytic_type', 'unknown')
    version = notification.get('version', 0)
    if analytic_type == 'decision_tree':
        model_data = {
            'type': 'decision_tree',
            'version': version,
            'thresholds': [random.uniform(20, 80) for _ in range(5)],
            'classes': ['good', 'average', 'poor'],
            'analytic_type': 'DT',
        }
    else:
        model_data = {
            'type': 'linear_regression',
            'version': version,
            'coefficients': [random.uniform(-1, 1) for _ in range(4)],
            'intercept': random.uniform(-10, 10),
            'analytic_type': 'MLR',
        }
    return [model_data, arrival_time, time.time()]

@SQify
def senml_parse_pred(raw_data):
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
    readings = message.get('e', [])
    features = [r.get('v', 0) for r in readings]
    parsed = {
        'sensor_id': message.get('bn', 'unknown'),
        'timestamp': message.get('bt', 0),
        'features': features,
        'raw_readings': readings,
    }
    return [parsed, arrival_time, time.time()]

@SQify
def decision_tree_classify(parsed_data, model_data):
    import sys, os, time
    global sq_state
    parsed = parsed_data[0]
    model = model_data[0]
    arrival_time = parsed_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('decision_tree_classify')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['current_model'] = {
            'thresholds': [30, 50, 70],
            'classes': ['good', 'average', 'poor'],
        }
    if model.get('type') == 'decision_tree':
        sq_state['current_model'] = model
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    features = parsed.get('features', [])
    thresholds = sq_state['current_model'].get('thresholds', [30, 50, 70])
    classes = sq_state['current_model'].get('classes', ['good', 'average', 'poor'])
    avg_feature = sum(features) / len(features) if features else 0
    if avg_feature < thresholds[0]:
        predicted_class = classes[0]
        confidence = 0.9
    elif avg_feature < thresholds[1] if len(thresholds) > 1 else 50:
        predicted_class = classes[1] if len(classes) > 1 else 'average'
        confidence = 0.7
    else:
        predicted_class = classes[2] if len(classes) > 2 else 'poor'
        confidence = 0.8
    result = {
        'sensor_id': parsed.get('sensor_id', 'unknown'),
        'timestamp': parsed.get('timestamp', 0),
        'classification': predicted_class,
        'confidence': confidence,
        'avg_feature': avg_feature,
        'analytic_type': 'DT',
    }
    return [result, arrival_time, time.time()]

@SQify
def linear_regression_predict(parsed_data, model_data):
    import sys, os, time
    global sq_state
    parsed = parsed_data[0]
    model = model_data[0]
    arrival_time = parsed_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('linear_regression')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['current_model'] = {
            'coefficients': [0.5, 0.3, 0.2],
            'intercept': 10.0,
        }
    if model.get('type') == 'linear_regression':
        sq_state['current_model'] = model
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    features = parsed.get('features', [])
    coefficients = sq_state['current_model'].get('coefficients', [0.5, 0.3, 0.2])
    intercept = sq_state['current_model'].get('intercept', 10.0)
    prediction = intercept
    for i, feature in enumerate(features):
        if i < len(coefficients):
            prediction += coefficients[i] * feature
    result = {
        'sensor_id': parsed.get('sensor_id', 'unknown'),
        'timestamp': parsed.get('timestamp', 0),
        'predicted_value': prediction,
        'analytic_type': 'MLR',
    }
    return [result, arrival_time, time.time()]

@SQify
def block_window_average(parsed_data):
    import sys, os, time
    global sq_state
    parsed = parsed_data[0]
    arrival_time = parsed_data[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('block_window_average')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['windows'] = {}
        sq_state['window_size'] = 10
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    sensor_id = parsed.get('sensor_id', 'unknown')
    features = parsed.get('features', [])
    if sensor_id not in sq_state['windows']:
        sq_state['windows'][sensor_id] = []
    window = sq_state['windows'][sensor_id]
    if features:
        window.append(sum(features) / len(features))
    if len(window) > sq_state['window_size']:
        window = window[-sq_state['window_size']:]
        sq_state['windows'][sensor_id] = window
    block_avg = sum(window) / len(window) if window else 0
    result = {
        'sensor_id': sensor_id,
        'timestamp': parsed.get('timestamp', 0),
        'block_average': block_avg,
        'window_size': len(window),
    }
    return [result, arrival_time, time.time()]

@SQify
def error_estimation(lr_result, bwa_result):
    import sys, os, time
    global sq_state
    lr_data = lr_result[0]
    bwa_data = bwa_result[0]
    arrival_time = lr_result[1]
    if sq_state.get('provider', None) is None:
        evals_path = os.path.join(os.getcwd(), 'evals')
        if evals_path not in sys.path:
            sys.path.insert(0, evals_path)
        from riotbench_provider import get_task_provider
        sq_state['provider'] = get_task_provider('error_estimation')
        sq_state['device_type'] = os.environ.get('TTPYTHON_DEVICE_TYPE', 'raspberry_pi_3')
        sq_state['error_history'] = []
    exec_time_ms = sq_state['provider'].get_execution_time(sq_state['device_type'])
    time.sleep(exec_time_ms / 1000)
    predicted = lr_data.get('predicted_value', 0)
    block_avg = bwa_data.get('block_average', 0)
    residual = abs(predicted - block_avg)
    sq_state['error_history'].append(residual)
    if len(sq_state['error_history']) > 100:
        sq_state['error_history'] = sq_state['error_history'][-100:]
    avg_error = sum(sq_state['error_history']) / len(sq_state['error_history'])
    result = {
        'sensor_id': lr_data.get('sensor_id', 'unknown'),
        'timestamp': lr_data.get('timestamp', 0),
        'predicted_value': predicted,
        'block_average': block_avg,
        'residual_error': residual,
        'average_error': avg_error,
        'analytic_type': 'ERR',
    }
    return [result, arrival_time, time.time()]

@SQify
def mqtt_publish_pred(error_result, dt_result):
    import sys, os, time
    global sq_state
    error_data = error_result[0]
    dt_data = dt_result[0]
    arrival_time = error_result[1]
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
    result = {
        'mqtt_msg_id': sq_state['publish_count'],
        'sensor_id': error_data.get('sensor_id', dt_data.get('sensor_id', 'unknown')),
        'timestamp': error_data.get('timestamp', 0),
        'classification': dt_data.get('classification'),
        'confidence': dt_data.get('confidence'),
        'predicted_value': error_data.get('predicted_value'),
        'block_average': error_data.get('block_average'),
        'residual_error': error_data.get('residual_error'),
    }
    return [result, arrival_time, time.time()]

@SQify
def pred_sink(mqtt_data):
    import os, time
    data = mqtt_data[0]
    arrival_time = mqtt_data[1]
    completion_time = time.time()
    outfile = os.environ.get('TTPYTHON_OUTPUT_FILE', '/tmp/eval_pred_output.txt')
    latency_ms = (completion_time - arrival_time) * 1000
    with open(outfile, 'a') as f:
        f.write(str(data.get('sensor_id', 'N/A')) + '\n')
    print('PRED done, latency=' + str(latency_ms) + 'ms')
    return 1

@GRAPHify
def eval_pred(trigger):
    A_1 = 1
    A_2 = 2
    with TTClock.root() as root_clock:
        start_time = READ_TTCLOCK(trigger, TTClock=root_clock)
        N = 100
        stop_time = start_time + (200000 * N)
        sampling_time = VALUES_TO_TTTIME(start_time, stop_time)
        sample_window = COPY_TTTIME(A_1, sampling_time)
        model_stop_time = start_time + (10000000 * 10)
        model_sampling_time = VALUES_TO_TTTIME(start_time, model_stop_time)
        model_window = COPY_TTTIME(A_2, model_sampling_time)
        with TTConstraint(name="cloud"):
            dt_analytic = 'decision_tree'
            dt_mqtt_notification = mqtt_subscribe_spout(model_window, dt_analytic, TTClock=root_clock, TTPeriod=10000000, TTPhase=0, TTDataIntervalWidth=5000000)
            dt_model = blob_download(dt_mqtt_notification)
            lr_analytic = 'linear_regression'
            lr_mqtt_notification = mqtt_subscribe_spout(model_window, lr_analytic, TTClock=root_clock, TTPeriod=10000000, TTPhase=2500000, TTDataIntervalWidth=5000000)
            lr_model = blob_download(lr_mqtt_notification)
        with TTConstraint(name="edge0"):
            workload = 'TAXI'
            data_stream = pred_data_spout(sample_window, workload, TTClock=root_clock, TTPeriod=200000, TTPhase=0, TTDataIntervalWidth=100000)
            parsed = senml_parse_pred(data_stream)
        with TTConstraint(name="edge1"):
            dt_result = decision_tree_classify(parsed, dt_model)
            lr_result = linear_regression_predict(parsed, lr_model)
            bwa_result = block_window_average(parsed)
        with TTConstraint(name="edge2"):
            error_result = error_estimation(lr_result, bwa_result)
            published = mqtt_publish_pred(error_result, dt_result)
            result = pred_sink(published)
