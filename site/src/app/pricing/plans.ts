export const plans = [
  { name: 'Free', monthly: 0, builds: 200 },
  { name: 'Team', monthly: 29, builds: 2000 },
  { name: 'Scale', monthly: 99, builds: 10000 },
] as const
export const extra = { builds: 1000, price: 8 }

export function quote(builds: number, isPublic: boolean) {
  if (isPublic) return { plan: 'Public', cost: 0 }
  const plan = plans.find((p) => builds <= p.builds) ?? plans[2]
  const blocks = Math.ceil(Math.max(0, builds - plan.builds) / extra.builds)
  return { plan: plan.name, cost: plan.monthly + blocks * extra.price }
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
