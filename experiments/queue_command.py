"""trusted local demonstration only: never expose as a public command endpoint"""
import argparse
from backend.database import migrate
from backend.commands import queue_aerator, cancel_queued
from backend.setup_demo import DEVICE


def main():
    parser = argparse.ArgumentParser(description='Queue or cancel a local simulated aerator command')
    sub = parser.add_subparsers(dest='action',required=True)
    create = sub.add_parser('create')
    create.add_argument('mode',choices=['manual_on','manual_off','auto'])
    create.add_argument('--duration',type=int,default=None,help='manual mode duration in seconds')
    create.add_argument('--output',type=int,default=1)
    cancel = sub.add_parser('cancel')
    cancel.add_argument('command_id')
    args = parser.parse_args()
    migrate()
    try:
        if args.action=='create':
            cmd = queue_aerator(DEVICE,{'output':args.output,'mode':args.mode,'duration_s':args.duration})
            print('Queued local demo command:',cmd)
        elif cancel_queued(DEVICE,args.command_id):
            print('Cancelled:',args.command_id)
        else:
            raise SystemExit('Only an existing queued command can be cancelled.')
    except ValueError as exc:
        raise SystemExit(str(exc))


if __name__=='__main__':
    main()
