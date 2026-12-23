// Which requests have one of TOKENS. Runs in nginx (njs), which knows less than a browser or Node: keep it plain.
import crypto from 'crypto'

/** From "Bearer <token>", or from "Basic" with the token as the password and any user name. */
function tokenOf (header) {
  const at = header.indexOf(' ')
  const kind = header.slice(0, Math.max(at, 0)).toLowerCase()
  const value = header.slice(at + 1)
  if (kind === 'bearer') return value
  if (kind !== 'basic') return ''
  const pair = Buffer.from(value, 'base64').toString()
  const colon = pair.indexOf(':')
  return colon < 0 ? '' : pair.slice(colon + 1)
}

/**
 * '1' or '0'. The configuration has digests of the tokens, not the tokens. Comparing digests is safe: how long
 * it takes depends on the digest of what was sent, which says nothing about a token.
 */
function allowed (r) {
  const token = tokenOf(r.headersIn.Authorization || '')
  if (!token) return '0'
  const digest = crypto.createHash('sha256').update(token).digest('hex')
  return r.variables.token_digests.split(' ').indexOf(digest) >= 0 ? '1' : '0'
}

export default { allowed }
