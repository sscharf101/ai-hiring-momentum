import argparse
from db import init_db, migrate_csv
from jobs import collect_live
from prices import update_prices
from wayback import backfill
from ats import collect_peers
from fundamentals import collect_sec_fundamentals

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    for cmd in ["init","collect","prices","peers","fundamentals"]:
        sub.add_parser(cmd)
    wb=sub.add_parser("backfill")
    wb.add_argument("--from-date",required=True)
    wb.add_argument("--to-date",required=True)
    mig=sub.add_parser("migrate")
    mig.add_argument("csv_path")
    mig.add_argument("--source",default="imported")
    a=parser.parse_args()
    if a.command=="init": init_db(); print("Database initialized")
    elif a.command=="collect": print(collect_live())
    elif a.command=="prices": print(update_prices())
    elif a.command=="peers": print(collect_peers())
    elif a.command=="fundamentals": print(collect_sec_fundamentals())
    elif a.command=="backfill": print(backfill(a.from_date,a.to_date))
    elif a.command=="migrate": print(migrate_csv(a.csv_path,a.source))
if __name__=="__main__": main()
