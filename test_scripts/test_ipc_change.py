# test_ipc_change.py
from ticktalkpython.IPC import RuntimeMsg, Message, Recipient

# Test that the new message type exists
try:
    msg_type = RuntimeMsg.InstantiateAndMapMultipleGraphs
    print("✅ New RuntimeMsg type exists:", msg_type)
except AttributeError as e:
    print("❌ IPC change not applied:", e)
    exit(1)

# Test creating a message with the new type
test_payload = ([], [], [])
test_msg = Message(
    RuntimeMsg.InstantiateAndMapMultipleGraphs,
    test_payload,
    Recipient.ProcessRuntimeManager
)
print("✅ Can create message with new type")
print("Message:", test_msg)