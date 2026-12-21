import React, { useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc.jsx';
import FormView from './FormView.jsx';
import EmailInput from './EmailInput.jsx';
import PasswordInput from './PasswordInput.jsx';
import Input from '../common/Input.jsx';
import Button from '../common/Button.jsx';
import Captcha from '../common/Captcha.jsx';
import useRecaptcha from '../common/useRecaptcha.js';
import LegalText from './LegalText.jsx';
import {
  pickFirstError,
  authError,
  postForm,
  requiredFieldValidate,
  emailValidate,
  onBlurValidate,
  onChangeClear,
} from './utils.js';
import { EMAIL_EXISTS_ERRORS } from './emailExistsErrors.js';

const FIELD_MAP = { email: 'email', password1: 'password', first_name: 'first', last_name: 'last' };
// 'required' is Django's stable error code (see sefaria/views.py::_web_register_errors) —
// not the message text, which is gettext_lazy and would vary by interface language.
const BACKEND_MESSAGES = { required: 'auth.required_field' };

const RegisterView = ({
  switchFlow,
  fields,
  setField,
  onBack,
  startProcess,
  endProcess,
  next,
  csrf,
  registerGoogleTarget,
  triggerApple,
  setActiveErrorHandler,
}) => {
  const [captchaError, setCaptchaError] = useState(null);
  const recaptchaSiteKey = Sefaria.recaptchaSiteKey;
  const captcha = useRecaptcha(recaptchaSiteKey, 'auth-captcha-slot');

  const onSubmit = async () => {
    startProcess();
    setCaptchaError(null);
    // Reuse the existing /register view's JSON ("noredirect") mode — keeps the
    // server-side captcha validation and full onboarding side effects.
    const body = new URLSearchParams();
    body.set('email', fields.email);
    body.set('password1', fields.password);
    body.set('first_name', fields.first);
    body.set('last_name', fields.last);
    body.set('g-recaptcha-response', captcha.getToken());
    body.set('next', next || '/');
    body.set('noredirect', '1');
    const { data, networkError } = await postForm('/register', body, csrf);
    if (networkError) {
      endProcess('failure', 'network_error');
      return { error: authError(null, 'auth.generic_error') };
    }
    if (data?.redirect) {
      endProcess('success', null, 'created_new_account');
      window.location.href = data.redirect;
      return;
    }
    const message = pickFirstError(data) || 'auth.generic_error';
    endProcess(
      'failure',
      Object.keys(data || {})
        .filter((key) => key !== '_auth')
        .map((key) => `${key}: ${data[key]}`)
        .join(' | ')
    );
    const newFieldErrors = {};
    let hasUnknownError = false;
    let emailExistsError = null;
    for (const [key, val] of Object.entries(data || {})) {
      if (key === '_auth' || key === 'captcha') continue;
      if (FIELD_MAP[key]) {
        const raw = typeof val === 'string' ? val : String(val);
        if (FIELD_MAP[key] === 'email' && EMAIL_EXISTS_ERRORS[raw]) {
          emailExistsError = EMAIL_EXISTS_ERRORS[raw];
        } else {
          newFieldErrors[FIELD_MAP[key]] = BACKEND_MESSAGES[raw] || raw;
        }
      } else {
        hasUnknownError = true;
      }
    }
    if (data?.captcha) setCaptchaError('auth.verify_not_robot');
    captcha.reset();
    const hasAuthError = !!data?._auth?.code;
    return {
      error: emailExistsError || (hasAuthError || hasUnknownError ? authError(data, message) : undefined),
      fieldErrors: newFieldErrors,
    };
  };

  return (
    <FormView
      cardClass="sefaria-auth-card--register-email"
      onBack={onBack}
      heading={<InterfaceText>auth.create_account</InterfaceText>}
      sub={
        <>
          <InterfaceText>auth.already_have_an_account</InterfaceText>{' '}
          <a href="/login" data-signup-source="register_crosslink" onClick={switchFlow('login')}>
            <InterfaceText>auth.log_in_link</InterfaceText>
          </a>
        </>
      }
      formId="register-form"
      onSubmit={onSubmit}
      registerGoogleTarget={registerGoogleTarget}
      triggerApple={triggerApple}
      setActiveErrorHandler={setActiveErrorHandler}
      onLinkClick={switchFlow('login')}
    >
      {({ fieldErrors, submitting, setFieldError }) => (
        <>
          <div className="sefaria-auth-fields">
            <EmailInput
              value={fields.email}
              setField={(k) => onChangeClear(k, setField(k), requiredFieldValidate, fieldErrors, setFieldError)}
              onBlur={(e) => setFieldError('email', requiredFieldValidate(fields.email) || emailValidate(e.target))}
              error={fieldErrors.email}
            />
            <PasswordInput
              autoComplete="new-password"
              value={fields.password}
              onChange={onChangeClear(
                'password',
                setField('password'),
                requiredFieldValidate,
                fieldErrors,
                setFieldError
              )}
              onBlur={onBlurValidate('password', () => requiredFieldValidate(fields.password), setFieldError)}
              error={fieldErrors.password}
            />
            <Input
              label="common.first_name"
              placeholder={Sefaria._('common.first_name')}
              name="first_name"
              value={fields.first}
              onChange={onChangeClear('first', setField('first'), requiredFieldValidate, fieldErrors, setFieldError)}
              onBlur={onBlurValidate('first', () => requiredFieldValidate(fields.first), setFieldError)}
              error={fieldErrors.first}
            />
            <Input
              label="common.last_name"
              placeholder={Sefaria._('common.last_name')}
              name="last_name"
              value={fields.last}
              onChange={onChangeClear('last', setField('last'), requiredFieldValidate, fieldErrors, setFieldError)}
              onBlur={onBlurValidate('last', () => requiredFieldValidate(fields.last), setFieldError)}
              error={fieldErrors.last}
            />
          </div>
          {recaptchaSiteKey && (
            <Captcha error={captchaError}>
              <div id="auth-captcha-slot" />
            </Captcha>
          )}
          <Button variant="sefaria-common-button auth-primary" size="fullwidth" disabled={submitting}>
            <InterfaceText>auth.create_account</InterfaceText>
          </Button>
          <LegalText />
        </>
      )}
    </FormView>
  );
};

RegisterView.propTypes = {
  switchFlow: PropTypes.func.isRequired,
  fields: PropTypes.shape({
    email: PropTypes.string.isRequired,
    password: PropTypes.string.isRequired,
    first: PropTypes.string.isRequired,
    last: PropTypes.string.isRequired,
  }).isRequired,
  setField: PropTypes.func.isRequired,
  onBack: PropTypes.func.isRequired,
  startProcess: PropTypes.func.isRequired,
  endProcess: PropTypes.func.isRequired,
  next: PropTypes.string,
  csrf: PropTypes.string,
  registerGoogleTarget: PropTypes.func,
  triggerApple: PropTypes.func,
  setActiveErrorHandler: PropTypes.func,
};

export default RegisterView;
