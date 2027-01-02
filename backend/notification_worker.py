"""Local simulation only: schedule reminders and record delivery attempts."""
import argparse
import json
import time
from backend.database import migrate
from backend.notifications import schedule_reminders, simulate_due


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--watch',action='store_true',help='poll every second')
    p.add_argument('--fail',action='store_true',help='simulate a delivery failure (no real message)')
    args=p.parse_args()
    migrate()
    print('SIMULATION ONLY: no external messages will be sent.',flush=True)
    try:
        while True:
            schedule_reminders()
            for result in simulate_due(fail=args.fail):
                print(json.dumps(result),flush=True)
            if not args.watch:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print('Simulator stopped.')


if __name__=='__main__':
    main()
