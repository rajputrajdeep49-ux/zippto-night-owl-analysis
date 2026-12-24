\# Zippto – Night Delivery Intelligence



\*\*Can Midnight Grocery Delivery Become Profitable?\*\*



An end-to-end Business Intelligence and Analytics project evaluating the demand, customer behaviour, operational performance, and unit economics of midnight grocery delivery.



\## Project Overview



Zippto investigates whether grocery delivery between \*\*12:00 AM and 4:00 AM (IST)\*\* can become a profitable business model.



The analysis covers four Indian cities:

\- Bengaluru

\- Mumbai

\- Gurugram

\- Hyderabad



\*\*Analysis Period:\*\* 3 August 2026 – 22 November 2026  

\*\*Launch Date:\*\* 28 September 2026



\## Key Business Questions



\- How much demand exists during midnight hours?

\- How does night delivery performance compare with daytime delivery?

\- Which cities are closer to profitability?

\- Do customers return for subsequent night orders?

\- Does free delivery increase midnight order frequency?

\- Can midnight delivery achieve positive contribution margin?



\## Technology Stack



\- Python

\- Pandas

\- DuckDB

\- SQL

\- Streamlit

\- Plotly

\- Git and GitHub



\## Project Structure



```text

zippto/

├── dashboard/

│   ├── app.py

│   └── assets/

├── outputs/

├── sql/

├── app.py

├── complete\_local.py

├── requirements.txt

└── zippto\_analysis.py

```



\## Key Findings



| Metric | Result |

|---|---:|

| Cleaned delivered orders | 316,981 |

| Night orders | 29,343 |

| Night share | 16.89% |

| Night AOV | ₹475.08 |

| Day AOV | ₹575.30 |

| Night on-time rate | 80.31% |

| Day on-time rate | 66.58% |

| Night CM per order | -₹22.78 |

| Day CM per order | ₹97.17 |

| Free delivery experiment lift | +14.85% |



\## Business Conclusion



The analysis identifies meaningful midnight demand and positive order-frequency lift in the randomized free-delivery experiment.



However, midnight delivery has negative contribution margin after accounting for fixed night-store costs.



The findings support targeted cost optimisation, city-level operational improvements, and carefully controlled incentive experiments before expansion.



\## Run Locally



Clone the repository:



```bash

git clone https://github.com/rajputrajdeep49-ux/zippto-night-owl-analysis.git

cd zippto-night-owl-analysis

```



Install dependencies:



```bash

pip install -r requirements.txt

```



Run the dashboard:



```bash

python -m streamlit run dashboard/app.py

```



\## Author



\*\*Rajdeep Rajput\*\*  

B.Tech – Artificial Intelligence and Machine Learning



GitHub: \[rajputrajdeep49-ux](https://github.com/rajputrajdeep49-ux)



\---



\*Developed as a Business Intelligence and Analytics hackathon project.\*

