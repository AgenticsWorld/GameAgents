import assert from 'node:assert/strict'
import test from 'node:test'
import {
  authorizationUrl, loginOriginOverride, parseAuthorizationCallback, serviceRegion,
} from '../dist/desktop-auth.js'

const BUILD = {schema: 1, channel: 'release', version: '1.0.0', buildHash: 'test'}
const SESSION = {verifier: 'verifier', challenge: 'challenge-value', state: 'state-value'}
const ENV_KEYS = [
  'GAMEAGENTS_SERVICE_ENV', 'GAMEAGENTS_DISTRIBUTION', 'GAMEAGENTS_SERVICE_API_ORIGIN', 'GAMEAGENTS_LOGIN_ORIGIN',
]

function withEnv(values, run) {
  const previous = Object.fromEntries(ENV_KEYS.map(key => [key, process.env[key]]))
  try {
    for (const key of ENV_KEYS) {
      if (values[key] === undefined) delete process.env[key]
      else process.env[key] = values[key]
    }
    run()
  } finally {
    for (const key of ENV_KEYS) {
      if (previous[key] === undefined) delete process.env[key]
      else process.env[key] = previous[key]
    }
  }
}

function withServiceEnvironment(value, run) {
  withEnv({GAMEAGENTS_SERVICE_ENV: value}, run)
}

test('production service environment signs in on gameagents.cc and keeps the GameAgents production API', () => {
  withServiceEnvironment('production', () => {
    assert.deepEqual(serviceRegion(BUILD), {
      environment: 'production',
      distribution: 's3',
      apiOrigin: 'https://api.agentics.world',
      ssoOrigin: 'https://gameagents.cc',
      authorizeUrl: 'https://gameagents.cc/authorize/',
      openrouterWrapperUrl: 'https://api.agentics.world/wrapper/openrouter',
      redirectUri: 'gameagents://gameagents.cc',
    })
  })
})

test('s3 production authorization URL opens the gameagents.cc /authorize/ page', () => {
  withServiceEnvironment('production', () => {
    assert.equal(
      authorizationUrl(serviceRegion(BUILD), SESSION),
      'https://gameagents.cc/authorize/?client_id=gameagents-desktop'
        + '&redirect_uri=gameagents%3A%2F%2Fgameagents.cc&response_type=code'
        + '&code_challenge=challenge-value&code_challenge_method=S256&state=state-value',
    )
  })
})

test('s3 production callback is accepted on the gameagents.cc host only', () => {
  withServiceEnvironment('production', () => {
    const {redirectUri} = serviceRegion(BUILD)
    assert.deepEqual(
      parseAuthorizationCallback('gameagents://gameagents.cc?code=abc&state=state-value', 'state-value', redirectUri),
      {code: 'abc'},
    )
    assert.deepEqual(
      parseAuthorizationCallback('gameagents://gameagents.cc/?code=abc&state=state-value', 'state-value', redirectUri),
      {code: 'abc'},
    )
    assert.equal(
      parseAuthorizationCallback('gameagents://gameagents.cc?code=abc&state=other', 'state-value', redirectUri),
      undefined,
    )
    assert.equal(
      parseAuthorizationCallback('gameagents://agentics.world?code=abc&state=state-value', 'state-value', redirectUri),
      undefined,
    )
  })
})

test('the development service needs a copy of the website to sign in on', () => {
  withServiceEnvironment('dev', () => {
    assert.throws(() => serviceRegion(BUILD), /needs GAMEAGENTS_LOGIN_ORIGIN/)
    withEnv({GAMEAGENTS_SERVICE_ENV: 'dev', GAMEAGENTS_LOGIN_ORIGIN: 'http://localhost:5291'}, () => {
      const region = serviceRegion(BUILD)
      assert.equal(region.apiOrigin, 'https://devapi.agentics.world')
      assert.equal(region.authorizeUrl, 'http://localhost:5291/authorize/')
      assert.equal(region.redirectUri, 'gameagents://gameagents.cc')
    })
  })
})

test('every build signs in on gameagents.cc, whatever its channel or requested distribution', () => {
  for (const channel of ['local', 'dev', 'release']) {
    withEnv({GAMEAGENTS_DISTRIBUTION: 'oss', GAMEAGENTS_SERVICE_ENV: undefined, GAMEAGENTS_LOGIN_ORIGIN: undefined}, () => {
      const region = serviceRegion({...BUILD, channel})
      assert.equal(region.authorizeUrl, 'https://gameagents.cc/authorize/')
      assert.equal(region.apiOrigin, 'https://api.agentics.world')
      assert.equal(region.distribution, 's3')
    })
  }
})

test('sign-in origin override replaces the s3 website origin', () => {
  withEnv({GAMEAGENTS_SERVICE_ENV: 'production', GAMEAGENTS_LOGIN_ORIGIN: 'http://localhost:4321/'}, () => {
    const region = serviceRegion(BUILD)
    assert.equal(region.apiOrigin, 'https://api.agentics.world')
    assert.equal(region.redirectUri, 'gameagents://gameagents.cc')
    assert.ok(authorizationUrl(region, SESSION).startsWith('http://localhost:4321/authorize/?client_id='))
  })
  withEnv({GAMEAGENTS_SERVICE_ENV: 'dev', GAMEAGENTS_LOGIN_ORIGIN: 'https://staging.gameagents.cc'}, () => {
    const region = serviceRegion(BUILD)
    assert.equal(region.apiOrigin, 'https://devapi.agentics.world')
    assert.equal(region.authorizeUrl, 'https://staging.gameagents.cc/authorize/')
  })
})

test('sign-in origin override accepts only https or a local http origin with a port', () => {
  assert.equal(loginOriginOverride(undefined), undefined)
  assert.equal(loginOriginOverride('  '), undefined)
  assert.equal(loginOriginOverride('https://staging.gameagents.cc'), 'https://staging.gameagents.cc')
  assert.equal(loginOriginOverride('https://staging.gameagents.cc/'), 'https://staging.gameagents.cc')
  assert.equal(loginOriginOverride('http://localhost:4321'), 'http://localhost:4321')
  assert.equal(loginOriginOverride('http://127.0.0.1:8080/'), 'http://127.0.0.1:8080')
  for (const value of [
    'http://gameagents.cc', 'http://localhost', 'http://127.0.0.1', 'http://192.168.1.2:4321',
    'ftp://gameagents.cc', 'javascript:alert(1)', 'gameagents.cc', 'not a url',
    'https://gameagents.cc/authorize/', 'https://gameagents.cc/?x=1', 'https://gameagents.cc/#/authorize',
    'https://user:pass@gameagents.cc',
  ]) {
    assert.throws(() => loginOriginOverride(value), /GAMEAGENTS_LOGIN_ORIGIN/, value)
  }
  withEnv({GAMEAGENTS_SERVICE_ENV: 'production', GAMEAGENTS_LOGIN_ORIGIN: 'http://evil.example'}, () => {
    assert.throws(() => serviceRegion(BUILD), /GAMEAGENTS_LOGIN_ORIGIN/)
  })
})

test('every build defaults to the production service, also local and dev ones', () => {
  withServiceEnvironment(undefined, () => {
    for (const channel of ['local', 'dev', 'release']) {
      const region = serviceRegion({...BUILD, channel})
      assert.equal(region.environment, 'production')
      assert.equal(region.authorizeUrl, 'https://gameagents.cc/authorize/')
    }
  })
})
