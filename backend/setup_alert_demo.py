"""seed only the local demo pond with the specification's unreviewed test values"""
import json
from pathlib import Path
from backend.database import connect,migrate,utc_now
from backend.setup_demo import POND
from backend.limit_models import Limits


def provision_limits():
    migrate()
    path=Path(__file__).resolve().parents[1]/'config'/'demo_limits.json'
    config=json.loads(path.read_text(encoding='utf-8'))
    limits={key:Limits.model_validate(value) for key,value in config['limits'].items()}
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM ponds WHERE id=?',(POND,)).fetchone():
            raise SystemExit('Demo pond missing. Run Day 9 setup first.')
        for key,value in limits.items():
            l=value.model_dump()
            db.execute('''INSERT INTO pond_limits
                        (pond_id,parameter,low_crit,low_warn,high_warn,high_crit,hysteresis,source,review_status,created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(pond_id,parameter) DO NOTHING''',
                       (POND,key,l['low_crit'],l['low_warn'],l['high_warn'],l['high_crit'],l['hysteresis'],
                        config['source'],'unreviewed',utc_now()))
    print('Unreviewed demonstration limits available; existing configuration unchanged.')
    print('For software testing only, NOT species advice.')


if __name__=='__main__':
    provision_limits()
