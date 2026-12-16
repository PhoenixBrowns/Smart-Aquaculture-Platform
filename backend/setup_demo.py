import secrets
from backend.database import connect, migrate, utc_now
from backend.device_api import token_hash

FARM = '4b9fa5b3-1a11-4a66-8ba3-93168a601e54'
POND = 'e92b00b2-88bc-4edd-a76f-bb461c167da2'
DEVICE = 'a1b2c3d4e5f6'


def provision():
    migrate()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM devices WHERE id=?',(DEVICE,)).fetchone():
            raise SystemExit('Demo device already exists; token is not shown again. Reuse the saved token.')
        stamp = utc_now()
        token = secrets.token_urlsafe(32)
        db.execute('INSERT INTO farms VALUES (?,?,?) ON CONFLICT(id) DO NOTHING',(FARM,'Demo farm',stamp))
        db.execute('INSERT INTO ponds VALUES (?,?,?,?) ON CONFLICT(id) DO NOTHING',(POND,FARM,'Demo pond',stamp))
        db.execute('INSERT INTO devices (id,farm_id,pond_id,status,token_hash,created_at) VALUES (?,?,?,?,?,?)',
                   (DEVICE,FARM,POND,'active',token_hash(token),stamp))
    print('Local demo device:', DEVICE)
    print('Save this token privately; it is displayed once:')
    print(token)


if __name__ == '__main__':
    provision()
