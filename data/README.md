# FraudShield Local Datasets Directory

Raw dataset files are ignored by `.gitignore` and stored locally by domain:

- `data/card/` — Sparkov Credit Card Transactions (`fraudTrain.csv`, `fraudTest.csv`)
- `data/bank_transfer/` — PaySim Bank Transfer & Mobile Money (`PS_20174392719_1491204439457_log.csv`)
- `data/ecommerce/` — Fraudulent E-Commerce Transactions (`Fraudulent_E-Commerce_Transaction_Data.csv`, `Fraudulent_E-Commerce_Transaction_Data_2.csv`)
- `data/account_takeover/` — Login Anomaly Dataset (`login_anomaly_dataset.csv`)
- `data/custom/` — Any user-uploaded labeled CSV for the Generic/Custom domain
- `dataset data/` — User-supplied supplementary datasets (`bank_fraud.csv`, `Digital_Payment_Fraud_Detection_Dataset.csv`)
