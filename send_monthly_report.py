from alerts import send_email
from trader_reports import monthly_report, save_report

subject, text, html = monthly_report()
path = save_report("monthly")
send_email(subject, text, html)
print(f"Monthly report sent. Saved copy: {path}")
