import assert from 'node:assert/strict';
import { makeSeriesChart, midpointRateSeries } from '../src/ui/CrossingCharts.js';

let assertions = 0;
const equal = (actual, expected, message) => { assert.equal(actual, expected, message); assertions++; };
const ok = (value, message) => { assert.ok(value, message); assertions++; };

const chart = makeSeriesChart([
  { timeMs: 0, value: 0 },
  { timeMs: 1000, value: 5 },
  { timeMs: 2000, value: 10 },
], { durationMs: 2000 });
equal(chart.maxValue, 10);
equal(chart.empty, false);
ok(chart.path.startsWith('M4.00,76.00'));
equal(chart.at(0).value, 0);
equal(chart.at(500).value, 2.5);
equal(chart.at(1000).value, 5);
equal(chart.at(1000).x, 160);
equal(chart.at(-100).value, 0);
equal(chart.at(3000).x, 316);
equal(chart.at(3000).value, 10);
ok(chart.at(500).y > chart.at(1500).y, 'larger counts rise on the chart');

const empty = makeSeriesChart([], { durationMs: 0 });
equal(empty.empty, true);
equal(empty.at(0).value, 0);
ok(Number.isFinite(empty.at(100).x));
ok(Number.isFinite(empty.at(100).y));

const clamped = makeSeriesChart([{ timeMs: 0, value: -4 }], { durationMs: 0 });
equal(clamped.at(0).value, 0, 'invalid negative event counts cannot draw inverted values');

const rates = midpointRateSeries([
  { timeMs: 0, value: 0 }, { timeMs: 30000, value: 4 },
  { timeMs: 60000, value: 8 }, { timeMs: 90000, value: 9 },
]);
equal(rates[0].value, 0);
equal(rates[1].value, 8, 'early rate normalizes by actual elapsed time');
equal(rates[2].value, 8, 'full window contains cumulative passages');
equal(rates[3].value, 5, 'the (30s, 90s] trailing window contains five passages');

console.log(`crossing chart tests passed (${assertions} assertions)`);
