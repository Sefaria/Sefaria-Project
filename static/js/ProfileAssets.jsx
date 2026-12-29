import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { InterfaceText, LoadingMessage } from './Misc';

const VISIBILITIES = ['private', 'unlisted', 'public'];

const assetPath = (id) => `/api/assets/${id}`;
const openPath = (id) => `${assetPath(id)}/open`;

const getAssets = async (uid) => {
  const response = await fetch(`${Sefaria.apiHost}/api/assets/user/${uid}`, { credentials: 'same-origin' });
  if (!response.ok) {
    throw new Error(`Assets could not be loaded (${response.status})`);
  }
  return response.json();
};

const send = async (method, id, payload) => {
  const response = await Sefaria.apiRequestWithBody(assetPath(id), null, payload, method, false);
  if (!response.ok) {
    throw new Error(`The asset was not changed (${response.status})`);
  }
};

/**
 * The Assets tab of a profile: interactive pages the user saved. A visitor sees the public ones; the owner sees all of
 * them and decides who can open each. Showing one in the reader's sidebar is offered to verified authors only.
 */
const ProfileAssets = ({ profile }) => {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const isOwner = Sefaria._uid === profile.id;

  useEffect(() => {
    let current = true;
    setData(null);
    setFailed(false);
    getAssets(profile.id).then(
      (loaded) => current && setData(loaded),
      () => current && setFailed(true)
    );
    return () => {
      current = false;
    };
  }, [profile.id]);

  if (failed) {
    return (
      <div className="emptyList" role="alert">
        <InterfaceText>user_profile.assets_load_failed</InterfaceText>
      </div>
    );
  }
  if (!data) {
    return <LoadingMessage />;
  }
  if (!data.assets.length) {
    return (
      <div className="emptyList">
        <div className="emptyListText">
          {isOwner ? (
            <InterfaceText>user_profile.no_assets_yet</InterfaceText>
          ) : (
            <>
              <InterfaceText>{profile.full_name}</InterfaceText>
              <InterfaceText>user_profile.hasnt_shared_any_assets_yet</InterfaceText>
            </>
          )}
        </div>
      </div>
    );
  }
  const replace = (id, asset) =>
    setData((before) => ({
      ...before,
      assets: before.assets.flatMap((a) => (a.id === id ? (asset ? [asset] : []) : [a])),
    }));
  return (
    <div className="profileAssets sans-serif">
      {data.assets.map((asset) => (
        <AssetListing
          key={asset.id}
          asset={asset}
          isOwner={isOwner}
          verified={!!data.verified}
          onChange={(changed) => replace(asset.id, changed)}
        />
      ))}
    </div>
  );
};
ProfileAssets.propTypes = {
  profile: PropTypes.object.isRequired,
};

const AssetListing = ({ asset, isOwner, verified, onChange }) => (
  <div className="profileAsset">
    {asset.hidden ? (
      <span className="profileAssetTitle" dir="auto">
        {asset.title}
      </span>
    ) : (
      <a className="profileAssetTitle" dir="auto" href={openPath(asset.id)} target="_blank" rel="noopener noreferrer">
        {asset.title}
      </a>
    )}
    {asset.description ? (
      <div className="profileAssetDescription" dir="auto">
        {asset.description}
      </div>
    ) : null}
    <div className="profileAssetRefs">
      {asset.refs.map((ref) => (
        <a key={ref} href={`/${Sefaria.normRef(ref)}`} data-target-module={Sefaria.LIBRARY_MODULE}>
          {Sefaria._r(ref)}
        </a>
      ))}
    </div>
    {asset.hidden ? <InterfaceText>user_profile.asset_taken_down</InterfaceText> : null}
    {isOwner ? <AssetControls asset={asset} verified={verified} onChange={onChange} /> : null}
  </div>
);
AssetListing.propTypes = {
  asset: PropTypes.object.isRequired,
  isOwner: PropTypes.bool.isRequired,
  verified: PropTypes.bool.isRequired,
  onChange: PropTypes.func.isRequired,
};

const AssetControls = ({ asset, verified, onChange }) => {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  const attempt = async (action, after) => {
    setBusy(true);
    setFailed(false);
    try {
      await action();
    } catch (e) {
      setFailed(true);
      setBusy(false);
      return;
    }
    setBusy(false);
    after();
  };
  const changeVisibility = (visibility) =>
    attempt(
      () => send('PATCH', asset.id, { visibility }),
      () => onChange({ ...asset, visibility, inSidebar: asset.inSidebar && visibility === 'public' })
    );
  const changeSidebar = (sidebar) =>
    attempt(
      () => send('PATCH', asset.id, { sidebar }),
      () => onChange({ ...asset, inSidebar: sidebar, sidebarIsCurrent: sidebar })
    );
  const remove = () => {
    if (window.confirm(Sefaria._('user_profile.asset_delete_confirm'))) {
      attempt(
        () => send('DELETE', asset.id),
        () => onChange(null)
      );
    }
  };
  const copyLink = async () => {
    setFailed(false);
    try {
      await navigator.clipboard.writeText(window.location.origin + openPath(asset.id));
      setCopied(true);
    } catch (e) {
      setFailed(true);
    }
  };

  return (
    <div className="profileAssetControls">
      <label>
        <InterfaceText>user_profile.asset_visibility</InterfaceText>{' '}
        <select value={asset.visibility} disabled={busy} onChange={(e) => changeVisibility(e.target.value)}>
          {VISIBILITIES.map((v) => (
            <option key={v} value={v}>
              {Sefaria._(`user_profile.asset_${v}`)}
            </option>
          ))}
        </select>
      </label>
      {verified ? (
        <label>
          <input
            type="checkbox"
            checked={asset.inSidebar}
            disabled={busy || asset.visibility !== 'public'}
            onChange={(e) => changeSidebar(e.target.checked)}
          />{' '}
          <InterfaceText>user_profile.asset_in_sidebar</InterfaceText>
        </label>
      ) : null}
      {verified && asset.inSidebar && !asset.sidebarIsCurrent ? (
        <button type="button" disabled={busy} onClick={() => changeSidebar(true)}>
          <InterfaceText>user_profile.asset_update_sidebar</InterfaceText>
        </button>
      ) : null}
      {asset.visibility === 'private' || asset.hidden ? null : (
        <button type="button" onClick={copyLink}>
          <InterfaceText>{copied ? 'user_profile.asset_link_copied' : 'user_profile.asset_copy_link'}</InterfaceText>
        </button>
      )}
      <button type="button" disabled={busy} onClick={remove}>
        <InterfaceText>common.delete</InterfaceText>
      </button>
      {failed ? (
        <span role="alert">
          <InterfaceText>user_profile.asset_change_failed</InterfaceText>
        </span>
      ) : null}
    </div>
  );
};
AssetControls.propTypes = {
  asset: PropTypes.object.isRequired,
  verified: PropTypes.bool.isRequired,
  onChange: PropTypes.func.isRequired,
};

export default ProfileAssets;
