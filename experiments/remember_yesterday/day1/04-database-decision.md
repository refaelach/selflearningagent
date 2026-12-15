user: We need to pick the database for Bluefin. DynamoDB or Postgres?
assistant: What does the dashboard need most?
user: Lots of reporting. Finance wants joins across invoices, customers and refunds.
assistant: Then Postgres. Those reporting joins are painful in DynamoDB and natural in SQL.
user: Agreed, we go with Postgres. Call the database bluefin_core.
assistant: Postgres, database name bluefin_core.
user: Backups: keep them for 35 days. Compliance asked for that number specifically.
assistant: Backup retention 35 days, per compliance.
