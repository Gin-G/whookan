# WhoKan

Find out who can. WhoKan is a skill directory for an organization: people list what they know, search for colleagues by skill, ask for help, and build a reputation from help they actually gave.

- **Skills**: add them one at a time or import a list. Each has a forum and a live chat room.
- **Help requests**: ask one colleague, or leave it open to anyone. Someone offers, helps, and gets credit when the person who asked confirms it.
- **Ranks**: Newcomer, Helper, Skilled, Expert, Master, from the number of people helped.

Live at https://whokan.nickknows.net

## Run it

```bash
docker compose up --build
```

Open http://localhost:8080. An empty database gets a few example people; sign in as `jane@example.com` with `password123`. Example people are never created when `ENVIRONMENT=production`.

## How it's built

FastAPI and PostgreSQL behind plain HTML and JavaScript, with Redis carrying chat between backend replicas. The interactive API reference is at http://localhost:8000/docs. Settings are listed in [.env.example](.env.example).

Redis also counts requests for the rate limits. Behind a proxy, set `CLIENT_IP_HEADER` to the header it puts the visitor's address in, or everyone shares one limit.

## Admins

Admins can suspend and delete accounts, merge skills and delete posts. Appoint the first from `whokan/backend` (in Kubernetes, with `kubectl exec` in the backend pod); they can appoint others on the Admin page.

```sh
python -m app.set_admin someone@example.com
```

Pushing to `main` runs the tests, builds the images and updates the Helm chart in `whohelm/`, which Argo CD deploys. Database migrations run when the backend starts.

[AGENTS.md](AGENTS.md) covers the layout, tests, deployment and gotchas. [IDEA.md](IDEA.md) has the to-do list.

## License

[MIT](LICENSE)
