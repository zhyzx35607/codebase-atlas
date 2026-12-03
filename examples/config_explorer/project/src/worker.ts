// The worker receives its database URL from its process environment.
const databaseUrl = process.env.DATABASE_URL ?? "sqlite:///./catalog.sqlite3";

export function connect(url: string = databaseUrl) {
  return { url };
}
