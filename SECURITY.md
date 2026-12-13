# Security policy

## Reporting a vulnerability

Please report security issues privately through
[GitHub's private vulnerability reporting](https://github.com/vprovorov/openrouter-skill/security/advisories/new)
(the **Report a vulnerability** button on the Security tab), not in a public
issue. You will get a reply as soon as possible, usually within a few days.

Especially relevant: anything that could expose an OpenRouter key (printing
it, logging it, sending it to a host other than `openrouter.ai`, or packaging
it where others can read it).

## Supported versions

Only the latest release gets fixes. Update with
`claude plugin marketplace update openrouter-skill`, or download the newest
`openrouter-plugin.zip` from Releases.

## Handling your key

- Never paste your key into an issue, a pull request or a screenshot.
- If a key may have leaked, revoke it at
  [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) and create
  a new one. A key with a credit limit keeps the damage small.
