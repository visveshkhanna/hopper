/** Quote a command only when YAML would read it as something else. */
function scalar(command: string): string {
  const plain = /^[\w./][^\n]*$/.test(command) && !/: |:$| #|\s$/.test(command)
  return plain ? command : JSON.stringify(command)
}

export function workflow(command: string, runners: number): string {
  const shards = Array.from({ length: runners }, (_, i) => i + 1).join(', ')
  return `jobs:
  test:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write # lets the job prove which repository it is
    strategy:
      fail-fast: false
      matrix:
        shard: [${shards}]
    steps:
      - uses: actions/checkout@v7
      # Install Python and your dependencies as usual.
      - uses: visveshkhanna/hopper@main
        with:
          run: ${scalar(command.trim() || 'pytest')}
          shard: \${{ matrix.shard }}
          shards: ${runners}
          url: \${{ vars.HOPPER_URL }}
`
}
