from alerts import send_email
from trader_reports import weekly_report, save_report

subject, text, html = weekly_report()
path = save_report("weekly")
send_email(subject, text, html)
print(f"Weekly report sent. Saved copy: {path}")
