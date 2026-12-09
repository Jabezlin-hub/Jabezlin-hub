# Hi, I'm Jabezlin Sam K 👋

3rd-year B.Tech CSE (AI/ML) student at SRM Institute of Science and Technology, Chennai.
I build applied machine-learning projects and full-stack apps that real people use.

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Jabezlin%20Sam-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/jabezlin-sam-0802443b9/)

## Projects

### 🌱 [AgriAI: ML crop recommender](https://github.com/Jabezlin-hub/Agri-Ai)
Recommends crops from soil nutrients, pH and climate, trained on 7,950 records across 64 crops.

- Compared 7 algorithms, tuned 3 with `RandomizedSearchCV`, and built a stacking ensemble selected by 5-fold cross-validation
- Exact Shapley values explain every recommendation; hierarchical clustering groups the crops into 7 families
- Right crop in the top 3 for **86%** of held-out records, and in the right crop family **96%** of the time
- Streamlit app with a soil-fix advisor and a climate stress test

<img src="https://raw.githubusercontent.com/Jabezlin-hub/Agri-Ai/main/docs/app-recommend.png" alt="AgriAI recommendation screen" width="640">

### 🎓 [SRM Admission Query AI Chatbot](https://github.com/Jabezlin-hub/srm-admission-ai-chatbot)
An admission assistant for SRM IST that answers questions with a locally hosted LLM (Llama 3 via Ollama).

- Answers are grounded in live MySQL data: questions about hostels, courses or fees pull current seats and fees into the prompt
- Next.js + TypeScript frontend, Express API, JWT and Google OAuth sign-in
- Role-based dashboards for admins, verified SRM students and visitors
- 9-table MySQL schema with views, a trigger and a stored function

### 🏫 Balamandir School Management System *(team project, in production; code private)*
A school ERP used by Balamandir Matriculation School (Tamil Nadu) for admins, teachers, students and parents.

- One Flutter codebase for **Android, Windows and web**, on Supabase (Postgres, Auth, Realtime)
- Students, fees, exams and report cards, timetables, transport, announcements, messaging and analytics
- **QR attendance** with a rotating code that refreshes every 20 seconds, plus a scan log
- Access control through Postgres **row-level security** across 28 migrations; files on Cloudflare R2 behind a Worker that checks each user's role
- PDF and Excel exports, bulk import from spreadsheets

## Tech

![Python](https://img.shields.io/badge/-Python-3776AB?logo=python&logoColor=white)
![scikit-learn](https://img.shields.io/badge/-scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![Pandas](https://img.shields.io/badge/-Pandas-150458?logo=pandas&logoColor=white)
![Streamlit](https://img.shields.io/badge/-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Flutter](https://img.shields.io/badge/-Flutter-02569B?logo=flutter&logoColor=white)
![Dart](https://img.shields.io/badge/-Dart-0175C2?logo=dart&logoColor=white)
![Supabase](https://img.shields.io/badge/-Supabase-3FCF8E?logo=supabase&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/-PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Cloudflare](https://img.shields.io/badge/-Cloudflare-F38020?logo=cloudflare&logoColor=white)
![Next.js](https://img.shields.io/badge/-Next.js-000000?logo=nextdotjs&logoColor=white)
![Node.js](https://img.shields.io/badge/-Node.js-339933?logo=nodedotjs&logoColor=white)
![MySQL](https://img.shields.io/badge/-MySQL-4479A1?logo=mysql&logoColor=white)
![Ollama](https://img.shields.io/badge/-Ollama-000000?logo=ollama&logoColor=white)
![TypeScript](https://img.shields.io/badge/-TypeScript-3178C6?logo=typescript&logoColor=white)
![Java](https://img.shields.io/badge/-Java-ED8B00?logo=openjdk&logoColor=white)

## Currently

- Building more applied AI/ML and full-stack projects
- Looking for internship opportunities in AI/ML and software development
