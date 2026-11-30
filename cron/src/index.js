// Starts the "Update data" GitHub workflow at 4 AM and 1 PM Pacific time.
//
// GitHub's own scheduler skipped runs, so Cloudflare's Cron Triggers start
// the workflow instead, through GitHub's workflow_dispatch API. Both runs do
// a full build; research done earlier today or yesterday is reused, so the
// 1 PM run only calls Claude for articles that still need researching.

export const RUN_HOURS = [4, 13]; // Pacific time
const TIME_ZONE = "America/Los_Angeles";

export function pacificHour(date) {
  return Number(new Intl.DateTimeFormat("en-US", {
    timeZone: TIME_ZONE, hour: "numeric", hourCycle: "h23",
  }).format(date));
}

export async function dispatch(env, fetchFn = fetch) {
  const url = `https://api.github.com/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}/dispatches`;
  const res = await fetchFn(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "Content-Type": "application/json",
      "User-Agent": "whatshappening-cron",
    },
    body: JSON.stringify({ ref: env.REF || "main" }),
  });
  if (res.status !== 204) {
    // Throwing marks this cron run as failed in the Cloudflare dashboard.
    throw new Error(`GitHub workflow dispatch failed: HTTP ${res.status} ${await res.text()}`);
  }
}

export default {
  async scheduled(controller, env, ctx) {
    const hour = pacificHour(new Date(controller.scheduledTime));
    if (!RUN_HOURS.includes(hour)) {
      console.log(`Not a run time (${hour}:xx Pacific); nothing to do.`);
      return;
    }
    if (!env.GITHUB_TOKEN) throw new Error("GITHUB_TOKEN secret is not set");
    await dispatch(env);
    console.log(`Started ${env.WORKFLOW} on ${env.REPO} (${hour}:xx Pacific).`);
  },
};
