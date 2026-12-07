import React from 'react';
import { Button, Checkbox, Drawer, Empty, Input, Segmented, Space, Tag, Tooltip } from 'antd';
import {
  PushpinOutlined,
  PushpinFilled,
  CloseOutlined,
  FilePdfOutlined,
  DeleteOutlined,
  RestOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { savedStatus, selectionKey } from '../utils/productUtils';

const { TextArea } = Input;

function ProductLibraryBody({
  products,
  currentIndex,
  schema,
  savedSignatures,
  searchQuery,
  onSearchChange,
  searchResult,
  libraryFilter,
  onFilterChange,
  visibleIndices,
  selectedKeys,
  onToggleSelect,
  onToggleSelectVisible,
  onClearSelected,
  onSelectProduct,
  onExportSelected,
  onDeleteSelected,
  onDeleteCurrent,
  onOpenTrash,
  deletingProducts,
  isPinned,
  canPin,
  onTogglePin,
  onClose,
}) {
  const draftCount = searchResult.indices.filter((i) => products[i]?.RecordStatus === 'draft').length;
  const confirmedCount = searchResult.indices.length - draftCount;
  const visibleSelected = visibleIndices.filter((i) => selectedKeys.has(selectionKey(products[i]))).length;
  const allVisibleSelected = visibleIndices.length > 0 && visibleSelected === visibleIndices.length;
  const someVisibleSelected = visibleSelected > 0 && visibleSelected < visibleIndices.length;

  return (
    <div className="kcg-library-shell">
      <div className="kcg-library-header">
        <div className="kcg-library-header-title">
          <strong>产品列表</strong>
          <span className="kcg-tabular-muted">共 {products.length} 款</span>
        </div>
        <Space size={4}>
          {canPin && (
            <Tooltip title={isPinned ? '取消固定（恢复抽屉模式）' : '固定在左侧'}>
              <Button
                type="text"
                size="small"
                icon={isPinned ? <PushpinFilled style={{ color: 'var(--kcg-accent)' }} /> : <PushpinOutlined />}
                onClick={onTogglePin}
              />
            </Tooltip>
          )}
          {!isPinned && (
            <Button type="text" size="small" icon={<CloseOutlined />} onClick={onClose} aria-label="关闭产品列表" />
          )}
        </Space>
      </div>

      <div className="kcg-library-controls">
        <div className="kcg-search-wrap">
          <TextArea
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="搜索 SKU 或品名（支持粘贴 Excel 多行，按粘贴顺序显示）"
            autoSize={{ minRows: 2, maxRows: 4 }}
            allowClear
            spellCheck={false}
          />
          {searchResult.total > 0 && (
            <div className="kcg-search-summary">
              匹配 {searchResult.matched} / {searchResult.total} 行 · 显示 {searchResult.indices.length} 款
              {searchResult.missing.length > 0 && (
                <span>
                  。未找到：{searchResult.missing.slice(0, 6).join('；')}
                  {searchResult.missing.length > 6 ? `；另有 ${searchResult.missing.length - 6} 行` : ''}
                </span>
              )}
            </div>
          )}
        </div>

        <Segmented
          block
          size="small"
          value={libraryFilter}
          onChange={onFilterChange}
          options={[
            { label: `全部 ${searchResult.indices.length}`, value: 'all' },
            { label: confirmedCount ? `已确认 ${confirmedCount}` : '已确认', value: 'confirmed' },
            { label: draftCount ? `草稿 ${draftCount}` : '草稿', value: 'draft' },
          ]}
        />

        <div className="kcg-selection-bar">
          <Checkbox
            checked={allVisibleSelected}
            indeterminate={someVisibleSelected}
            disabled={!visibleIndices.length}
            onChange={(e) => onToggleSelectVisible(e.target.checked, visibleIndices)}
          >
            全选当前
          </Checkbox>
          <div className="kcg-selection-meta">
            <span className="kcg-tabular-muted">
              已勾选 {selectedKeys.size} 款
              {selectedKeys.size > visibleSelected ? `（${selectedKeys.size - visibleSelected} 款在筛选外）` : ''}
            </span>
            {selectedKeys.size > 0 && (
              <Button type="link" size="small" onClick={onClearSelected} style={{ padding: '0 4px' }}>
                清空
              </Button>
            )}
          </div>
        </div>
      </div>

      <div className="kcg-library-list">
        {visibleIndices.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={products.length ? '没有匹配的产品' : '产品列表为空'}
            style={{ margin: '32px 0' }}
          />
        ) : (
          visibleIndices.map((i) => {
            const p = products[i];
            const key = selectionKey(p);
            const checked = selectedKeys.has(key);
            const active = i === currentIndex;
            const status = savedStatus(p, schema, savedSignatures);
            const isDraft = p.RecordStatus === 'draft';
            return (
              <div key={key + '-' + i} className={`kcg-product-item${active ? ' is-active' : ''}`}>
                <Checkbox
                  checked={checked}
                  onChange={(e) => onToggleSelect(p, e.target.checked)}
                  aria-label={`勾选 ${p.SKU} ${p.ChineseName || p.ProductName || '未命名'}`}
                />
                <Button
                  type="default"
                  className="kcg-product-card"
                  onClick={() => onSelectProduct(i)}
                >
                  <div className="kcg-product-card-top">
                    <span className="kcg-product-sku">{p.SKU || '新产品'}</span>
                    <Space size={4}>
                      {p.LabelMode === 'combo' && <Tag color="purple" bordered={false} style={{ margin: 0, fontSize: 11, lineHeight: '18px' }}>组合</Tag>}
                      {isDraft && <Tag color="orange" bordered={false} style={{ margin: 0, fontSize: 11, lineHeight: '18px' }}>草稿</Tag>}
                    </Space>
                  </div>
                  <div className="kcg-product-name">{p.ChineseName || p.ProductName || '未命名'}</div>
                  <div className="kcg-product-meta">
                    <span>{p.NetWeight || '未填净重'}</span>
                    <span>·</span>
                    <span className={status === '有未保存修改' ? 'is-dirty' : ''}>{status}</span>
                  </div>
                </Button>
              </div>
            );
          })
        )}
      </div>

      <div className="kcg-library-footer">
        <div className="kcg-library-footer-grid">
          <Button
            type={selectedKeys.size > 0 ? 'primary' : 'default'}
            ghost={selectedKeys.size > 0}
            size="small"
            icon={<FilePdfOutlined />}
            disabled={!selectedKeys.size || deletingProducts}
            onClick={onExportSelected}
          >
            导出勾选 PDF{selectedKeys.size ? ` (${selectedKeys.size})` : ''}
          </Button>
          <Button
            danger
            size="small"
            icon={<DeleteOutlined />}
            disabled={!selectedKeys.size || deletingProducts}
            onClick={onDeleteSelected}
          >
            删除勾选
          </Button>
          <Button
            danger
            size="small"
            icon={<DeleteOutlined />}
            disabled={!products.length || deletingProducts}
            onClick={onDeleteCurrent}
          >
            删除当前
          </Button>
          <Button
            size="small"
            icon={<RestOutlined />}
            onClick={onOpenTrash}
          >
            回收站
          </Button>
        </div>
      </div>
    </div>
  );
}

const ProductDrawer = React.memo(function ProductDrawer(props) {
  const { open, isPinned, canPin, onClose } = props;

  if (isPinned && canPin) {
    return (
      <aside className="kcg-pinned-library" aria-label="产品列表">
        <ProductLibraryBody {...props} />
      </aside>
    );
  }

  if (!open) {
    return null;
  }

  return (
    <Drawer
      open={open}
      onClose={onClose}
      placement="left"
      width="min(500px, 92vw)"
      closable={false}
      styles={{ body: { padding: 0, display: 'flex', flexDirection: 'column', height: '100%' } }}
      className="kcg-product-drawer"
    >
      <ProductLibraryBody {...props} />
    </Drawer>
  );
});

export default ProductDrawer;
