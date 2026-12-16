import React from 'react';
import PropTypes from 'prop-types';
import { useConcept } from './store';
import { CONCEPTS } from './concepts';

// If a concept's component throws, show today's UI instead of blanking the page.
class SlotBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error) {
    console.error(`superlang: ${this.props.name} failed`, error);
  }
  componentDidUpdate(prevProps) {
    if (prevProps.concept !== this.props.concept && this.state.failed) {
      this.setState({ failed: false });
    }
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/**
 * A place in the app where a concept may replace today's control.
 * Renders `fallback` (today's UI) unless the active concept provides a component for `name`.
 * The concept component receives every other prop, plus `fallback`.
 */
const SuperlangSlot = ({ name, fallback = null, ...props }) => {
  const concept = useConcept();
  const Component = CONCEPTS[concept]?.slots?.[name];
  if (!Component) {
    return fallback;
  }
  return (
    <SlotBoundary name={`${concept}.${name}`} concept={concept} fallback={fallback}>
      <Component fallback={fallback} {...props} />
    </SlotBoundary>
  );
};
SuperlangSlot.propTypes = {
  name: PropTypes.string.isRequired,
  fallback: PropTypes.node,
};

export default SuperlangSlot;
