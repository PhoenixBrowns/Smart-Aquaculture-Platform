import json
from backend.commands import inspect_commands
from backend.database import migrate
from backend.setup_demo import DEVICE


if __name__=='__main__':
    migrate()
    print(json.dumps(inspect_commands(DEVICE),indent=2))
