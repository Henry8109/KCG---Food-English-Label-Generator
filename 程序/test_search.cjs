const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

const utilsPath = path.resolve(__dirname, '../frontend/src/utils/productUtils.js');
const raw = fs.readFileSync(utilsPath, 'utf8');
const modCode = raw.replace(/^export\s+/gm, '') + '\nmodule.exports = { searchProducts, selectionKey, orderedSelection };';
const fn = new Function('module', 'exports', modCode);
const mod = { exports: {} };
fn(mod, mod.exports);
const { searchProducts: search, selectionKey, orderedSelection } = mod.exports;

const items = [
  { SKU: '001', ProductName: 'Longan Embracing Lotus Seeds', ChineseName: '桂圆抱莲子' },
  { SKU: '002', ProductName: 'Lotus Seed Cake', ChineseName: '莲子糕' },
  { SKU: '003', ProductName: 'Red Dates', ChineseName: '红枣' },
  { SKU: '0010', ProductName: 'Lotus Seed Cake', ChineseName: '莲子糕大包装' },
];
const original = JSON.stringify(items);
function result(q) {
  return JSON.parse(JSON.stringify(search(items, q)));
}
assert.deepEqual(result('003\r\n001\r\n002').indices, [2, 0, 1]);
assert.deepEqual(result('SKU\tProductName\r\n002\tLotus Seed Cake\r\n001\tLongan Embracing Lotus Seeds').indices, [1, 0]);
assert.deepEqual(result('红枣\n桂圆抱莲子').indices, [2, 0]);
assert.deepEqual(result('001').indices, [0]); // Exact SKU must not select 0010.
assert.deepEqual(result('Lotus Seed Cake').indices, [1, 3]); // Preserve all exact name matches.
assert.deepEqual(result('red dates\n001\nred dates').indices, [2, 0]);
assert.deepEqual(result('００３\n\n 001 ').indices, [2, 0]);
assert.deepEqual(result('Embracing Lotus').indices, [0]);
assert.deepEqual(result('002\tOld name').indices, [1]); // SKU wins over an outdated copied name.
assert.deepEqual(result('产品编号 / SKU\t英文品名 / ProductName\n003\tRed Dates').indices, [2]);
assert.equal(result('003\nNO-MATCH\n001').matched, 2);
assert.deepEqual(result('003\nNO-MATCH\n001').missing, ['no-match']);
assert.deepEqual(result('').indices, [0, 1, 2, 3]);
assert.equal(JSON.stringify(items), original); // Search never reorders or edits stored products.
const selectedItems = items.map((p, i) => ({ ...p, _savedId: 'record-' + i }));
const keys = new Set([selectionKey(selectedItems[0]), selectionKey(selectedItems[2])]);
assert.equal(orderedSelection(selectedItems, [2, 0, 1, 3], keys).map((p) => p.SKU).join(','), '003,001');
assert.equal(orderedSelection(selectedItems, [1, 2], keys).map((p) => p.SKU).join(','), '003,001');
assert.equal(orderedSelection(selectedItems, [2, 0], new Set()).length, 0);
selectedItems[0].SKU = 'RENAMED';
assert.equal(orderedSelection(selectedItems, [0], keys)[0].SKU, 'RENAMED');
console.log('批量顺序、Excel 双列、重复项、未匹配、前导零、模糊搜索及资料保留检查通过');
