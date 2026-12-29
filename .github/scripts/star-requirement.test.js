'use strict';

/**
 * Tests for the Star Requirement gate.
 * Run with: node --test .github/scripts/star-requirement.test.js
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const {
  MARKER,
  isBot,
  isExempt,
  isStargazer,
  hasStarred,
  decide,
  buildComment,
  buildPassComment,
} = require('./star-requirement.js');

const OWNER = 'Zul-Qarnain';

test('starred contributor passes', () => {
  const result = decide({
    user: { login: 'alice', type: 'User' },
    owner: OWNER,
    starred: true,
  });
  assert.deepEqual(result, { pass: true, reason: 'starred' });
});

test('unstarred contributor fails', () => {
  const result = decide({
    user: { login: 'alice', type: 'User' },
    owner: OWNER,
    starred: false,
  });
  assert.deepEqual(result, { pass: false, reason: 'not-starred' });
});

test('repository owner is exempt even without starring', () => {
  const result = decide({
    user: { login: 'Zul-Qarnain', type: 'User' },
    owner: OWNER,
    starred: false,
  });
  assert.deepEqual(result, { pass: true, reason: 'exempt' });
});

test('owner exemption is case-insensitive', () => {
  assert.equal(
    isExempt({ user: { login: 'zul-qarnain' }, owner: OWNER }),
    true,
  );
});

test('bots are exempt (type Bot and [bot] suffix)', () => {
  assert.equal(isBot({ login: 'dependabot[bot]', type: 'Bot' }), true);
  assert.equal(isBot({ login: 'github-actions[bot]', type: 'User' }), true);
  assert.equal(isBot({ login: 'alice', type: 'User' }), false);
  const result = decide({
    user: { login: 'dependabot[bot]', type: 'Bot' },
    owner: OWNER,
    starred: false,
  });
  assert.deepEqual(result, { pass: true, reason: 'exempt' });
});

test('collaborators are exempt', () => {
  const result = decide({
    user: { login: 'maintainer-friend', type: 'User' },
    owner: OWNER,
    isCollaborator: true,
    starred: false,
  });
  assert.deepEqual(result, { pass: true, reason: 'exempt' });
});

test('isStargazer matches logins case-insensitively', () => {
  const stargazers = [{ login: 'Alice' }, { login: 'bob' }];
  assert.equal(isStargazer('alice', stargazers), true);
  assert.equal(isStargazer('BOB', stargazers), true);
  assert.equal(isStargazer('carol', stargazers), false);
  assert.equal(isStargazer('', stargazers), false);
  assert.equal(isStargazer('alice', []), false);
});

test('hasStarred finds a stargazer on a later page', async () => {
  const pages = {
    1: [{ login: 'a' }, { login: 'b' }],
    2: [{ login: 'c' }, { login: 'Target' }],
    3: [{ login: 'd' }],
  };
  let fetched = 0;
  const fetchPage = async (page) => {
    fetched += 1;
    return pages[page] || [];
  };
  assert.equal(await hasStarred(fetchPage, 'target', 2), true);
  assert.equal(fetched, 2, 'stops paging once found');
});

test('hasStarred returns false after the last short page', async () => {
  const pages = {
    1: [{ login: 'a' }, { login: 'b' }],
    2: [{ login: 'c' }],
  };
  const fetchPage = async (page) => pages[page] || [];
  assert.equal(await hasStarred(fetchPage, 'nobody', 2), false);
});

test('hasStarred handles an empty stargazer list', async () => {
  assert.equal(await hasStarred(async () => [], 'alice'), false);
});

test('gate comment asks for a star and carries the marker', () => {
  const body = buildComment({ login: 'alice', owner: OWNER, repo: 'ddplot' });
  assert.ok(body.includes(MARKER));
  assert.ok(body.includes('@alice'));
  assert.ok(body.includes('https://github.com/Zul-Qarnain/ddplot'));
  assert.ok(/star/i.test(body));
});

test('pass comment thanks the contributor and carries the marker', () => {
  const body = buildPassComment({ login: 'alice' });
  assert.ok(body.includes(MARKER));
  assert.ok(body.includes('@alice'));
});
