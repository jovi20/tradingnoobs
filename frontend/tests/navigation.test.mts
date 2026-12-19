import test from 'node:test'
import assert from 'node:assert/strict'

import {
  getMobileBottomNavigationItems,
  getVisibleNavigationItems,
  isNavigationItemActive,
} from '../lib/navigation.ts'
import { normalizeEffectiveCapabilities } from '../lib/effective-capabilities.ts'

test('regular users see decisions and research after timeline while keeping daily on desktop', () => {
  const items = getVisibleNavigationItems('user')
  assert.deepEqual(items.map((item) => item.href), [
    '/timeline',
    '/decisions',
    '/research',
    '/assets',
    '/positions',
    '/daily',
    '/settings',
  ])
})

test('mobile bottom navigation replaces daily with decisions and keeps 5 product tabs', () => {
  const userBottom = getMobileBottomNavigationItems(getVisibleNavigationItems('user'))
  assert.deepEqual(userBottom.map((item) => item.href), [
    '/timeline',
    '/decisions',
    '/research',
    '/assets',
    '/positions',
  ])
  assert.equal(userBottom.length, 5)
  assert.equal(userBottom.some((item) => item.href === '/decisions'), true)
  assert.equal(userBottom.some((item) => item.href === '/daily'), false)

  const adminBottom = getMobileBottomNavigationItems(getVisibleNavigationItems('admin'))
  assert.deepEqual(adminBottom.map((item) => item.href), [
    '/timeline',
    '/decisions',
    '/research',
    '/assets',
    '/positions',
  ])
  assert.equal(adminBottom.length, 5)
})

test('optional navigation consumes explicit effective capabilities only', () => {
  const enabled = normalizeEffectiveCapabilities({ AI_INSIGHTS: true })
  const items = getVisibleNavigationItems('user', enabled)

  assert.equal(items.some((item) => item.href === '/insights'), true)
  assert.equal(getVisibleNavigationItems('user').some((item) => item.href === '/insights'), false)
})

test('admins receive a separated ops item after product navigation', () => {
  const items = getVisibleNavigationItems('admin')
  assert.equal(items.at(-3)?.href, '/admin/ops')
  assert.equal(items.at(-3)?.section, 'ops')
  assert.equal(items.at(-2)?.href, '/admin/jobs')
  assert.equal(items.at(-2)?.section, 'ops')
  assert.equal(items.at(-1)?.href, '/settings')
})

test('navigation active state handles nested paths, decisions routes, and shared research-strategies section', () => {
  assert.equal(isNavigationItemActive('/positions', '/positions/abc123'), true)
  assert.equal(isNavigationItemActive('/timeline', '/timeline'), true)
  assert.equal(isNavigationItemActive('/timeline', '/dashboard'), false)
  assert.equal(isNavigationItemActive('/decisions', '/decisions'), true)
  assert.equal(isNavigationItemActive('/decisions', '/decisions/new'), true)
  assert.equal(isNavigationItemActive('/decisions', '/decisions/weekly'), true)
  assert.equal(isNavigationItemActive('/decisions', '/decisions/imp-001'), true)
  assert.equal(isNavigationItemActive('/decisions', '/daily'), false)
  assert.equal(isNavigationItemActive('/daily', '/daily'), true)
  assert.equal(isNavigationItemActive('/research', '/research'), true)
  assert.equal(isNavigationItemActive('/research', '/research/2026-12-14-morning'), true)
  assert.equal(isNavigationItemActive('/research', '/strategies'), true)
  assert.equal(isNavigationItemActive('/research', '/positions'), false)
})
