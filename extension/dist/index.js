"use strict";
var edaEsbuildExportName = (() => {
  /**
   * 下单前照妖镜 (LCEDA-Bringup Mirror) — 嘉立创 EDA 专业版原生扩展入口
   * 采用官方 EasyEDA Pro SDK 要求的 IIFE + edaEsbuildExportName 导出格式，零第三方依赖。
   */

  const IFRAME_ID = 'lceda-bringup-mirror-panel';

  function showToast(msg, type) {
    try {
      if (typeof eda !== 'undefined' && eda.sys_ToastMessage && eda.sys_ToastMessage.showMessage) {
        eda.sys_ToastMessage.showMessage(msg, type || 'info');
        return;
      }
    } catch (_) {}
    try {
      if (typeof eda !== 'undefined' && eda.sys_Message && eda.sys_Message.showToastMessage) {
        eda.sys_Message.showToastMessage(msg, type || 'info');
      }
    } catch (_) {}
  }

  function activate() {
    // 扩展加载即完成注册，无需额外后台任务或外部连接
  }

  async function openMirror() {
    try {
      if (typeof eda === 'undefined' || !eda.sys_IFrame || !eda.sys_IFrame.openIFrame) {
        showToast('当前环境不支持内联面板（请升级嘉立创 EDA 专业版）', 'warn');
        return false;
      }
      const ok = await eda.sys_IFrame.openIFrame(
        '/iframe/index.html',
        540,
        740,
        IFRAME_ID,
        {
          title: '下单前照妖镜 · LCEDA-Bringup',
          maximizeButton: true,
          minimizeButton: true,
          minimizeStyle: 'collapsed',
        }
      );
      if (!ok) {
        showToast('未能打开照妖镜面板，请先打开一份 PCB 文档重试', 'warn');
      }
      return ok;
    } catch (err) {
      showToast('打开照妖镜失败：' + (err && err.message ? err.message : String(err)), 'error');
      return false;
    }
  }

  async function runQuickAudit() {
    try {
      if (typeof eda === 'undefined') {
        return { ok: false, error: 'eda unavailable' };
      }
      const comps = (eda.pcb_PrimitiveComponent && eda.pcb_PrimitiveComponent.getAll)
        ? ((await eda.pcb_PrimitiveComponent.getAll()) || [])
        : [];
      if (!comps.length) {
        showToast('未检测到 PCB 器件，请先打开目标 PCB 标签页后再点「照妖镜」', 'warn');
        return { ok: false, error: 'no_pcb_components' };
      }
      let drcText = 'DRC 未执行';
      if (eda.pcb_Drc && eda.pcb_Drc.check) {
        try {
          const res = await eda.pcb_Drc.check(true, false, true);
          if (Array.isArray(res)) {
            drcText = res.length === 0 ? '原生 DRC: 0 错误' : ('原生 DRC: ' + res.length + ' 项');
          } else if (res === true) {
            drcText = '原生 DRC: 0 错误';
          } else if (res === false) {
            drcText = '原生 DRC: 未通过';
          } else {
            drcText = '原生 DRC: 未返回';
          }
        } catch (_) {
          drcText = '原生 DRC: 跳过';
        }
      }
      showToast('已就绪（' + comps.length + ' 器件｜' + drcText + '），正在打开照妖镜深度体检…', 'info');
      return await openMirror();
    } catch (err) {
      showToast('快速体检失败：' + (err && err.message ? err.message : String(err)), 'error');
      return { ok: false, error: String(err) };
    }
  }

  return {
    activate,
    openMirror,
    runQuickAudit,
  };
})();
