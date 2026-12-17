from trader_reports import weekly_report

subject, text, _ = weekly_report()
print(subject)
print("=" * len(subject))
print(text)
