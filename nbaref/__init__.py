"""nbaref — official NBA reference data and situational features (session arena/ccf111af).

Only official NBA pages are read (www.nba.com server-rendered __NEXT_DATA__ and the official
injury-report PDFs). Every derived row keeps the URL it came from. Values that cannot be
confirmed are left blank (None) and flagged; nothing is inferred or filled.
"""
SEASON = "2026-27"
