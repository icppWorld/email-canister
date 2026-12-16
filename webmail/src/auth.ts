// Sign-in with id.ai. The e2e build swaps in a fixed key, because a passkey
// ceremony cannot be automated; the branch is compiled out of a real build.

import {
  AuthClient,
  SessionGoneError,
  SupersededError,
} from '@icp-sdk/auth/client'
import type { Identity } from '@icp-sdk/core/agent'

import { errorText, expiryRefused } from './api'
import { deployment } from './settings'

const SESSION_NS = BigInt(7 * 24 * 60 * 60) * 1_000_000_000n

// setTimeout overflows above this, so longer waits are taken in steps
const MAX_TIMER_MS = 2 ** 31 - 1

export type Session = {
  current(): Promise<Identity | null>
  signIn(): Promise<Identity>
  signOut(): Promise<void>
  // Calls onEnd once when the sign-in ends: it expires, or another tab signs
  // out. Returns a function that stops watching.
  watch(onEnd: () => void): () => void
}

// A local network with `ii: true` serves Internet Identity at id.ai.localhost
// on the gateway that serves this page, with mainnet's canister id
function localIdentityProvider() {
  const { protocol, port } = window.location
  return {
    authorizeUrl: `${protocol}//id.ai.localhost:${port}/authorize`,
    canisterId: 'rdmx6-jaaaa-aaaaa-aaadq-cai',
  }
}

// What to do about each failure the sign-in library names by these texts. The
// second also ends a sign-in that another tab took over, or whose window did
// not answer for 10 seconds
const SIGN_IN_ERRORS = new Map([
  [
    'Signer window could not be opened',
    'Your browser blocked the sign-in window. Allow pop-ups for this page, then try again.',
  ],
  [
    'Channel was closed before a response was received',
    'Sign-in was closed before it finished. Try again.',
  ],
  [
    'Communication channel is closed',
    'Sign-in was closed before it finished. Try again.',
  ],
  [
    'Communication channel could not be established within a reasonable time',
    'The sign-in window closed before Internet Identity answered. Try again, and check your connection if it keeps happening.',
  ],
])

function signInErrorText(error: unknown): string {
  if (expiryRefused(error)) return errorText(error)
  if (error instanceof SupersededError)
    return 'Another sign-in or sign-out in this browser took over. Try again.'
  const text = errorText(error)
  return (
    SIGN_IN_ERRORS.get(text) ??
    `Sign-in did not finish. Try again. If it keeps failing, send your administrator this: ${text}`
  )
}

function realSession(): Session {
  const { network, derivationOrigin } = deployment()
  const local = network === 'local'
  const client = new AuthClient({
    identityProvider: local ? localIdentityProvider() : undefined,
    derivationOrigin: derivationOrigin ?? undefined,
    // A popup, not a tab: a tab hides this page, the browser then slows its
    // timers, and the sign-in's heartbeat to Internet Identity times out on a
    // slow step such as a security key's PIN. Smaller than a window, so it
    // never covers this page entirely
    windowOpenerFeatures: 'toolbar=0,location=0,menubar=0,width=500,height=650',
    agentOptions: { host: window.location.origin, shouldFetchRootKey: local },
  })
  return {
    async current() {
      await client.ready()
      return client.isAuthenticated() ? client.getIdentity() : null
    },
    // The idle limit is left to id.ai, whose default is also 7 days
    async signIn() {
      try {
        return await client.signIn({ maxTimeToLive: SESSION_NS })
      } catch (error) {
        throw new Error(signInErrorText(error), { cause: error })
      }
    },
    async signOut() {
      try {
        await client.signOut()
      } catch (error) {
        // Internet Identity had ended it already
        if (error instanceof SessionGoneError) return
        // The client forgets the sign-in here whether or not Internet Identity
        // answers, unless it failed before it began
        throw new Error(
          client.isAuthenticated()
            ? 'Sign-out did not finish. Reload this page, then sign out again.'
            : 'You are signed out in this browser, but the sign-in could not be ended at Internet Identity. It ends by itself within 7 days.',
          { cause: error }
        )
      }
    },
    watch(onEnd) {
      let timer: ReturnType<typeof setTimeout> | undefined
      let ended = false
      // Expiry changes nothing in storage, so the client reports it to no
      // subscriber; a timer and a check on return to the tab catch it instead
      const check = () => {
        if (ended) return
        clearTimeout(timer)
        const status = client.getStatus()
        if (status.state !== 'signed-in') {
          ended = true
          onEnd()
          return
        }
        timer = setTimeout(
          check,
          Math.min(
            Math.max(status.expiresAtMs - Date.now(), 0) + 1000,
            MAX_TIMER_MS
          )
        )
      }
      const unsubscribe = client.subscribe(check)
      document.addEventListener('visibilitychange', check)
      check()
      return () => {
        ended = true
        clearTimeout(timer)
        unsubscribe()
        document.removeEventListener('visibilitychange', check)
      }
    },
  }
}

export async function createSession(): Promise<Session> {
  if (import.meta.env.MODE === 'e2e') {
    const { e2eSession } = await import('./e2e_session')
    return e2eSession()
  }
  return realSession()
}
