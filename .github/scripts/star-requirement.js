'use strict';

/**
 * Star Requirement gate for pull requests.
 *
 * GitHub has no native "star before contributing" setting, so this is a
 * status check: a PR author who has not starred the repository gets a
 * friendly comment and a failing check until they star it and the check
 * re-runs (new push, or close + reopen the PR).
 *
 * The pure decision logic lives here so it can be unit-tested with
 * `node --test .github/scripts/star-requirement.test.js`.
 * The workflow (.github/workflows/star-requirement.yml) only wires this
 * logic to the GitHub API. It runs on pull_request_target and never
 * checks out or executes code from the PR head.
 */

const MARKER = '<!-- star-requirement -->';

function normalize(login) {
  return String(login || '').trim().toLowerCase();
}

function isBot(user) {
  if (!user) return false;
  if (user.type === 'Bot') return true;
  return normalize(user.login).endsWith('[bot]');
}

/**
 * People who never need to star: the repository owner, bots
 * (Dependabot etc.), and collaborators with write access.
 */
function isExempt({ user, owner, isCollaborator = false }) {
  if (!user || !user.login) return false;
  if (normalize(user.login) === normalize(owner)) return true;
  if (isBot(user)) return true;
  if (isCollaborator) return true;
  return false;
}

/** Case-insensitive membership test against one page of stargazers. */
function isStargazer(login, stargazers) {
  const target = normalize(login);
  if (!target) return false;
  return (stargazers || []).some((entry) => {
    const name = typeof entry === 'string' ? entry : entry && entry.login;
    return normalize(name) === target;
  });
}

/**
 * Walk stargazer pages (1-based) until the login is found or a page
 * comes back empty/short. `fetchPage(page)` must resolve to an array of
 * users (or logins). Early-exits as soon as the login is found, so a
 * popular repository does not need every page fetched for early stars.
 */
async function hasStarred(fetchPage, login, perPage = 100) {
  for (let page = 1; ; page += 1) {
    const entries = await fetchPage(page);
    if (!entries || entries.length === 0) return false;
    if (isStargazer(login, entries)) return true;
    if (entries.length < perPage) return false;
  }
}

/**
 * Final decision for a PR author.
 * Returns { pass, reason } where reason is one of
 * 'exempt' | 'starred' | 'not-starred'.
 */
function decide({ user, owner, isCollaborator = false, starred = false }) {
  if (isExempt({ user, owner, isCollaborator })) {
    return { pass: true, reason: 'exempt' };
  }
  if (starred) return { pass: true, reason: 'starred' };
  return { pass: false, reason: 'not-starred' };
}

function buildComment({ login, owner, repo }) {
  return [
    MARKER,
    `Hi @${login}, thanks for the pull request! ⭐`,
    '',
    `Before this PR can pass its checks, please **star this repository**: ` +
      `open https://github.com/${owner}/${repo} and click the **Star** ` +
      'button at the top right. Starring helps the project get discovered ' +
      'and is how contributors here show support.',
    '',
    'Once you have starred it, push a new commit to this PR branch ' +
      '(or close and reopen the PR) and the **Star Requirement** check ' +
      'will re-run and pass.',
  ].join('\n');
}

function buildPassComment({ login }) {
  return [
    MARKER,
    `Thanks for starring the repository, @${login}! ⭐ ` +
      'The **Star Requirement** check now passes.',
  ].join('\n');
}

module.exports = {
  MARKER,
  normalize,
  isBot,
  isExempt,
  isStargazer,
  hasStarred,
  decide,
  buildComment,
  buildPassComment,
};
