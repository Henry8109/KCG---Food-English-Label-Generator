import React, { useRef } from 'react';
import { Button, Dropdown, Popover, Space } from 'antd';
import {
  MenuUnfoldOutlined,
  MenuFoldOutlined,
  FileExcelOutlined,
  UploadOutlined,
  DownloadOutlined,
  CameraOutlined,
  PlusOutlined,
  CloudSyncOutlined,
  FolderOpenOutlined,
  HistoryOutlined,
  SaveOutlined,
  DownOutlined,
} from '@ant-design/icons';

export default React.memo(function TopBar({
  productsCount,
  currentIndex,
  selectedCount,
  drawerOpen,
  drawerPinned,
  onToggleDrawer,
  onImportFile,
  onDownloadTemplate,
  onExportExcel,
  onOpenOcr,
  onAddProduct,
  workspaceDotState,
  workspaceDraftText,
  workspaceDraftError,
  workspaceDraftTitle,
  onRetryDraft,
  workspaceBackupText,
  workspaceBackupError,
  workspaceBackupTitle,
  workspaceUsageText,
  workspaceUsageTitle,
  backupBusy,
  onBackupNow,
  onOpenBackupModal,
  onOpenWorkspaceFolder,
}) {
  const fileInputRef = useRef(null);

  const excelMenuItems = [
    {
      key: 'import',
      icon: <UploadOutlined />,
      label: '导入 Excel / CSV',
      onClick: () => fileInputRef.current?.click(),
    },
    {
      key: 'template',
      icon: <FileExcelOutlined />,
      label: '下载导入模板',
      onClick: onDownloadTemplate,
    },
    { type: 'divider' },
    {
      key: 'export',
      icon: <DownloadOutlined />,
      label: selectedCount > 0 ? `导出勾选的 Excel（${selectedCount}）` : '导出编辑后的 Excel',
      disabled: !productsCount,
      onClick: onExportExcel,
    },
  ];

  const workspaceContent = (
    <div className="workspace-popover-body">
      <div className="workspace-status-list">
        <div
          className={`workspace-status-row${workspaceDraftError ? ' is-error' : ''}`}
          title={workspaceDraftTitle}
          onClick={workspaceDraftError ? onRetryDraft : undefined}
          role={workspaceDraftError ? 'button' : 'status'}
        >
          {workspaceDraftText}
        </div>
        <div
          className={`workspace-status-row${workspaceBackupError ? ' is-error' : ''}`}
          title={workspaceBackupTitle}
        >
          {workspaceBackupText}
        </div>
        <div className="workspace-status-row" title={workspaceUsageTitle}>
          {workspaceUsageText}
        </div>
      </div>
      <div className="workspace-popover-actions">
        <Button
          size="small"
          type="primary"
          ghost
          icon={<SaveOutlined />}
          loading={backupBusy}
          onClick={onBackupNow}
        >
          立即备份
        </Button>
        <Button size="small" icon={<HistoryOutlined />} onClick={onOpenBackupModal}>
          恢复备份
        </Button>
        <Button size="small" icon={<FolderOpenOutlined />} onClick={onOpenWorkspaceFolder}>
          打开文件夹
        </Button>
      </div>
    </div>
  );

  return (
    <header className="kcg-topbar">
      <div className="kcg-topbar-left">
        <div className="kcg-brand">
          <img className="kcg-brand-logo" src="assets/kcg-logo.png" alt="KCG" width={30} height={30} />
          <h1 className="kcg-brand-title">KCG食品英文标签生成器</h1>
        </div>

        <span className="kcg-topbar-divider" aria-hidden="true" />

        <Button
          className="kcg-switcher-trigger"
          icon={drawerOpen || drawerPinned ? <MenuFoldOutlined /> : <MenuUnfoldOutlined />}
          onClick={onToggleDrawer}
        >
          <span>产品列表</span>
          <span className="kcg-switcher-count">
            {productsCount ? `${currentIndex + 1}/${productsCount}` : '0'}
          </span>
        </Button>
      </div>

      <div className="kcg-topbar-right">
        <input
          ref={fileInputRef}
          type="file"
          accept=".xlsx,.csv"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onImportFile(file);
            e.target.value = '';
          }}
        />

        <Space size={8} wrap={false}>
          <Button className="kcg-dark-btn" icon={<CameraOutlined />} onClick={onOpenOcr}>
            OCR / 文本解析
          </Button>

          <Button className="kcg-dark-btn" icon={<PlusOutlined />} onClick={onAddProduct}>
            新增产品
          </Button>

          <Dropdown menu={{ items: excelMenuItems }} trigger={['click']} placement="bottomRight">
            <Button className="kcg-dark-btn" icon={<FileExcelOutlined />}>
              Excel <DownOutlined style={{ fontSize: 10 }} />
            </Button>
          </Dropdown>

          <Popover
            content={workspaceContent}
            trigger="click"
            placement="bottomRight"
            overlayClassName="kcg-workspace-popover"
          >
            <Button className="kcg-dark-btn kcg-workspace-btn">
              <span className={`kcg-status-dot is-${workspaceDotState}`} aria-hidden="true" />
              <CloudSyncOutlined />
              <span className="kcg-hide-sm">资料与备份</span>
            </Button>
          </Popover>
        </Space>
      </div>
    </header>
  );
});
