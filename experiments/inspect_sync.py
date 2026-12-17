import json
from backend.database import connect
from backend.setup_demo import DEVICE

with connect() as db:
    device = db.execute('SELECT id, last_seen_at, last_reading_at FROM devices WHERE id=?',
                        (DEVICE,)).fetchone()
    state = db.execute('SELECT state_json,synced_at FROM device_sync_state WHERE device_id=?',
                       (DEVICE,)).fetchone()
    print('Device:', dict(device) if device else None)
    if state:
        print('Synced at:', state['synced_at'])
        print(json.dumps(json.loads(state['state_json']), indent=2))
    else:
        print('No successful sync yet.')
