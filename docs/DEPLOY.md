# Deploying MediMove (when needed)

MediMove runs locally for now. These steps give judges a public HTTPS link later, and HTTPS also lets
the phone camera scan QR codes. Everything is on free tiers. You create the three accounts; nothing
else needs changing in the code.

| Part | Host | Notes |
| --- | --- | --- |
| Database | Neon (Postgres) | Free. Region: Singapore. |
| API | Render (Docker, `render.yaml`) | Free tier sleeps after 15 min idle; the first visit then takes about a minute. Open it before presenting. |
| Web | Vercel | Root directory `web`. |

## 1. Database (Neon)

1. Create a project in the Singapore region.
2. Copy the connection string (`postgresql://...?sslmode=require`). The API accepts it as is.

## 2. API (Render)

1. New → Blueprint → this GitHub repo. Render reads `render.yaml`.
2. Set `DATABASE_URL` to Neon's connection string, and `CORS_ORIGINS` to the Vercel address (step 3; set it after).
3. On start it migrates, seeds only if the database is empty, then serves. Check `https://<api>.onrender.com/health`.

## 3. Web (Vercel)

1. New Project → this GitHub repo, root directory `web`.
2. Environment variable `NEXT_PUBLIC_API_URL` = `https://<api>.onrender.com`.
3. Deploy, then put the Vercel address in Render's `CORS_ORIGINS` and redeploy the API.

## Before presenting

- Open the API's `/health` a minute ahead so it is awake (free tier).
- On the Dashboard as Supervisor, press **Restart story at 11 PM**.
- The site has no login: anyone with the link can use every screen, including Restart.
