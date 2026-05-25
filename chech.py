# check.py
from database.db import get_conn
conn = get_conn()
rows = conn.execute("""
    SELECT m.full_name, c.provider_name, c.item_name, c.claimed_gross_amount 
    FROM claim_line c 
    JOIN member m ON m.id = c.member_id
    WHERE c.provider_name LIKE '%SehaTech%'
    LIMIT 10
""").fetchall()
for r in rows:
    print(dict(r))