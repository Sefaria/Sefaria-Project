/* Testing done using Jest */
// The Assets tab of a profile: what a visitor sees, and the owner's controls.
import React from 'react';
import ReactDOM from 'react-dom';
import { act, Simulate } from 'react-dom/test-utils';
import ProfileAssets from '../ProfileAssets';
import Sefaria from '../sefaria/sefaria';

jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {
    apiHost: '',
    LIBRARY_MODULE: 'library',
    _: (k) => k,
    _r: (ref) => ref,
    normRef: (ref) => ref.replace(/ /g, '_').replace(/:/g, '.'),
    apiRequestWithBody: jest.fn(),
  },
}));
jest.mock('../Misc', () => ({
  __esModule: true,
  InterfaceText: ({ children }) => children,
  LoadingMessage: () => 'loading',
}));

const profile = { id: 7, full_name: 'Dina' };
const asset = (over = {}) => ({
  id: 'a1',
  title: 'The Seven Days',
  description: 'Creation, day by day',
  refs: ['Genesis 1:1-5'],
  ...over,
});
const owned = (over = {}) =>
  asset({ visibility: 'unlisted', hidden: false, inSidebar: false, sidebarIsCurrent: false, ...over });

let container;
const flush = () => act(() => new Promise((r) => setTimeout(r, 0)));
const render = async (data, uid, status = 200) => {
  Sefaria._uid = uid;
  global.fetch = jest.fn(() => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(data) }));
  act(() => {
    ReactDOM.render(<ProfileAssets profile={profile} />, container);
  });
  await flush();
};
const button = (text) => [...container.querySelectorAll('button')].find((b) => b.textContent === text);

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  Sefaria.apiRequestWithBody.mockReset();
  Sefaria.apiRequestWithBody.mockResolvedValue({ ok: true });
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});

test('a visitor sees the asset, opening in its own tab, and no controls', async () => {
  await render({ assets: [asset()] }, 99);
  expect(global.fetch.mock.calls[0][0]).toBe('/api/assets/user/7');
  const link = container.querySelector('.profileAssetTitle');
  expect(link.getAttribute('href')).toBe('/api/assets/a1/open');
  expect(link.getAttribute('target')).toBe('_blank');
  expect(link.getAttribute('rel')).toContain('noopener');
  expect(container.querySelector('.profileAssetRefs a').getAttribute('href')).toBe('/Genesis_1.1-5');
  expect(container.querySelector('.profileAssetControls')).toBeNull();
});

test('the owner changes who can open it; an unverified owner is not offered the sidebar', async () => {
  await render({ assets: [owned()], verified: false }, 7);
  expect(container.querySelector('input[type=checkbox]')).toBeNull();
  const select = container.querySelector('select');
  select.value = 'public';
  Simulate.change(select);
  await flush();
  expect(Sefaria.apiRequestWithBody.mock.calls).toEqual([
    ['/api/assets/a1', null, { visibility: 'public' }, 'PATCH', false],
  ]);
  expect(container.querySelector('select').value).toBe('public');
});

test('a refused change says so and leaves the asset as it was', async () => {
  Sefaria.apiRequestWithBody.mockResolvedValue({ ok: false, status: 500 });
  await render({ assets: [owned()], verified: false }, 7);
  const select = container.querySelector('select');
  select.value = 'public';
  Simulate.change(select);
  await flush();
  expect(container.querySelector('[role=alert]').textContent).toBe('user_profile.asset_change_failed');
  expect(container.querySelector('select').value).toBe('unlisted');
});

test('a verified owner lists a public asset in the sidebar, and leaving public takes it out', async () => {
  await render({ assets: [owned({ visibility: 'public' })], verified: true }, 7);
  const box = () => container.querySelector('input[type=checkbox]');
  box().checked = true;
  Simulate.change(box());
  await flush();
  expect(Sefaria.apiRequestWithBody.mock.calls[0][2]).toEqual({ sidebar: true });
  expect(box().checked).toBe(true);
  const select = container.querySelector('select');
  select.value = 'private';
  Simulate.change(select);
  await flush();
  expect(box().checked).toBe(false);
  expect(box().disabled).toBe(true);
  expect(button('user_profile.asset_copy_link')).toBeUndefined();
});

test('a newer version can be brought to the sidebar', async () => {
  await render({ assets: [owned({ visibility: 'public', inSidebar: true })], verified: true }, 7);
  Simulate.click(button('user_profile.asset_update_sidebar'));
  await flush();
  expect(Sefaria.apiRequestWithBody.mock.calls[0][2]).toEqual({ sidebar: true });
  expect(button('user_profile.asset_update_sidebar')).toBeUndefined();
});

test('deleting asks first', async () => {
  await render({ assets: [owned()], verified: false }, 7);
  window.confirm = jest.fn(() => false);
  Simulate.click(button('common.delete'));
  await flush();
  expect(Sefaria.apiRequestWithBody).not.toHaveBeenCalled();
  window.confirm = jest.fn(() => true);
  Simulate.click(button('common.delete'));
  await flush();
  expect(Sefaria.apiRequestWithBody.mock.calls[0][3]).toBe('DELETE');
  expect(container.textContent).toContain('user_profile.no_assets_yet');
});

test('a taken-down asset is not a link', async () => {
  await render({ assets: [owned({ hidden: true })], verified: false }, 7);
  expect(container.querySelector('a.profileAssetTitle')).toBeNull();
  expect(container.textContent).toContain('user_profile.asset_taken_down');
});

test('empty and failed states', async () => {
  await render({ assets: [] }, 99);
  expect(container.textContent).toContain('user_profile.hasnt_shared_any_assets_yet');
  ReactDOM.unmountComponentAtNode(container);
  await render({}, 99, 500);
  expect(container.querySelector('[role=alert]').textContent).toBe('user_profile.assets_load_failed');
});
