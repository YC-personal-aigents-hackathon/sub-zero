# Subzero dashboard

Use web chat to cancel a subscription, review any action that needs approval, and see the agent's activity and proof that renewal is off.

## Run locally

1. From the repository root, start the mock sites in one terminal.

   ```sh
   uv run python -m mocksites.server
   ```

   IronGym is available at [localhost:8001/irongym/](http://localhost:8001/irongym/). For a local browser, set `BROWSER_BACKEND=local` and `MOCKSITE_URL=http://localhost:8001` in the root `.env`, then run `uv run patchright install chromium`. Notte's cloud browser needs a publicly reachable mock-site URL. See the [mock-site README](../mocksites/README.md).

2. Set up the root `.env` using the [agent's environment template](../.env.example). Start the runtime from the repository root in another terminal.

   ```sh
   DASHBOARD_ORIGIN=http://localhost:3000 uv run uvicorn agent.runtime:app --port 8010
   ```

3. From the repository root, set up the dashboard in a third terminal.

   ```sh
   cd dashboard
   npm install
   cp .env.example .env.local
   ```

   Fill in `.env.local` using the table below, then run `npm run dev` and open [localhost:3000](http://localhost:3000). If you change the dashboard port, set `DASHBOARD_ORIGIN` to the exact browser origin, including the port, and restart the agent.

| Dashboard variable | Value |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | URL of the Supabase project used by the agent |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key for that project |
| `NEXT_PUBLIC_AGENT_API_URL` | `http://localhost:8010` for local use |
| `NEXT_PUBLIC_DEMO_USER` | Optional fixed demo user ID. If unset, each browser creates a `web-<uuid>` and keeps it in localStorage across reloads. |

The dashboard uses the anon key only. Keep the service-role key and all other secrets in the agent's environment.
The browser ID separates dashboard state for the demo; it is client-controlled and is not an authentication boundary. Setting `NEXT_PUBLIC_DEMO_USER` makes visitors share that ID.

## Live updates

The dashboard uses Supabase Realtime to follow agent activity in `events`, refresh the ledger when `subscriptions` change, and update past runs when `cancel_requests` change. It reads through the project's row-level security policies with the anon key. Apply the repository migrations to enable Realtime and read access. [Supabase migrations](../supabase/migrations/)

The dashboard reloads pending approvals when the agent emits a relevant workflow event. Chat and approval decisions go through the agent API.

The header checks the agent's `GET /health` every 15 seconds. If the header says the agent is unreachable while it is running, verify the configured API URL and the agent's `DASHBOARD_ORIGIN`.

## Deploy on Vercel

1. Import the GitHub repo into Vercel, choose the Next.js preset, and set the **Root Directory** to `dashboard`. [Vercel project setup](https://vercel.com/docs/monorepos)
2. Set the `NEXT_PUBLIC_*` variables from the table in the Vercel project settings. Use the agent API's public HTTPS base URL for `NEXT_PUBLIC_AGENT_API_URL`. Vercel builds these values into the browser bundle, so redeploy after changing them. [Next.js environment variables](https://nextjs.org/docs/app/guides/environment-variables)
3. On the deployed agent API, set `DASHBOARD_ORIGIN` to the exact dashboard origin, such as `https://your-project.vercel.app`, and restart the agent. Use the stable demo domain, with the scheme and without a trailing slash or path. The agent allows one origin at a time.
4. Open the Vercel deployment URL and check that the header shows **Agent online** and the ledger loads. The agent API and mock site run separately from Vercel.

From `dashboard/`, run `npm run lint` and `npm run build` before opening a PR.
