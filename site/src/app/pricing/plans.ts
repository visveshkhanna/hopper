export const plans = [
  { name: 'Free', monthly: 0, builds: 200 },
  { name: 'Team', monthly: 29, builds: 2000 },
  { name: 'Scale', monthly: 99, builds: 10000 },
] as const
export const extra = { builds: 1000, price: 8 }

export function quote(builds: number, isPublic: boolean) {
  if (isPublic) return { plan: 'Public', cost: 0 }
  const plan = plans.find((p) => builds <= p.builds) ?? plans[2]
  const over = Math.max(0, builds - plan.builds)
  // Each extra build is charged, not blocks of 1,000. Rounded to the cent.
  const cents = Math.round((over * extra.price * 100) / extra.builds)
  return { plan: plan.name, cost: plan.monthly + cents / 100 }
}

export function estimate(runs: number, configurations: number, isPublic: boolean) {
  const builds = runs * configurations * 30
  if (
    !Number.isSafeInteger(runs) ||
    runs < 0 ||
    !Number.isSafeInteger(configurations) ||
    configurations < 1 ||
    !Number.isSafeInteger(builds)
  )
    return null
  return { builds, ...quote(builds, isPublic) }
}
