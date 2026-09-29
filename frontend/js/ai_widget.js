/**
 * AI 助手悬浮球组件
 * - 悬浮于右下角，可拖曳至任意位置（位置记忆，localStorage）
 * - 单击：展开/收起小窗问答
 * - 双击：全屏进入对话页面 (ai_assistant.html)
 *
 * 使用方式：在任意页面引入（需先引入 js/config.js）：
 *   <script src="js/ai_widget.js" defer></script>
 *
 * 依赖：js/config.js 中的 API.AI.*；localStorage 的 auth_token / auth_user
 */
(function () {
  'use strict';
  if (window.__AI_WIDGET_LOADED__) return;
  window.__AI_WIDGET_LOADED__ = true;

  var AVATAR_SRC = 'img/ai-avatar.svg';
  var FULL_URL = '/ai_assistant.html';
  var POS_KEY = 'ai_widget_pos';
  var POPUP_POS_KEY = 'ai_widget_popup_pos';

  /* ---------------- 认证 (see js/utils.js) ---------------- */

  /* ---------------- 样式 ---------------- */
  var css = [
    '#aiw-avatar{position:fixed;right:28px;bottom:32px;width:64px;height:64px;border-radius:50%;',
    'cursor:pointer;z-index:99998;background:transparent;overflow:visible;touch-action:none;user-select:none;-webkit-user-select:none;',
    'box-shadow:0 0 0 2px rgba(5,213,255,.55),0 10px 32px rgba(5,213,255,.40),0 0 60px rgba(5,213,255,.22);',
    'transition:transform .45s cubic-bezier(.34,1.8,.4,1),box-shadow .3s;}',
    '#aiw-avatar .aiw-svg{width:100%;height:100%;display:block;border-radius:50%;pointer-events:none;',
    'animation:aiwFloat 3.6s ease-in-out infinite;}',
    '@keyframes aiwFloat{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}',
    '#aiw-avatar:hover{transform:scale(1.1);box-shadow:0 0 0 2px rgba(5,213,255,.85),0 12px 40px rgba(5,213,255,.55),0 0 74px rgba(5,213,255,.32);}',
    '#aiw-avatar:active{transform:scale(.93);}',
    '#aiw-avatar::before{content:"";position:absolute;inset:-2px;border-radius:50%;border:2px solid rgba(5,213,255,.5);',
    'animation:aiwPulse 2.4s ease-out infinite;pointer-events:none;}',
    '@keyframes aiwPulse{0%{transform:scale(1);opacity:.75}70%{transform:scale(1.5);opacity:0}100%{transform:scale(1.5);opacity:0}}',
    '#aiw-avatar .aiw-ring{position:absolute;inset:-3px;border-radius:50%;border:2px solid rgba(5,213,255,.85);',
    'animation:aiwRing .65s ease-out forwards;pointer-events:none;}',
    '@keyframes aiwRing{0%{transform:scale(.55);opacity:1}100%{transform:scale(2.2);opacity:0}}',
    '#aiw-avatar.dragging{transition:none;transform:scale(1.14) rotate(var(--aiw-tilt,6deg));cursor:grabbing;}',
    '#aiw-avatar.aiw-thinking{animation:aiwThinkFlash 1.3s ease-in-out infinite;}',
    '@keyframes aiwThinkFlash{0%,100%{box-shadow:0 0 0 2px rgba(217,70,239,.55),0 10px 32px rgba(217,70,239,.35),0 0 55px rgba(217,70,239,.22);}50%{box-shadow:0 0 0 3px rgba(217,70,239,.95),0 10px 48px rgba(217,70,239,.8),0 0 95px rgba(217,70,239,.55);}}',
    '#aiw-avatar.aiw-dock-top{z-index:100001;}',
    '#aiw-head{cursor:grab;}',
    '#aiw-head.aiw-head-dragging{cursor:grabbing;}',
    '#aiw-head .aiw-ibtn{cursor:pointer;}',
    '#aiw-avatar.aiw-happy{animation:aiwHappy .7s cubic-bezier(.36,1.6,.4,1);}',
    '@keyframes aiwHappy{0%{transform:scale(1)}35%{transform:scale(1.22) rotate(-6deg)}70%{transform:scale(.96) rotate(4deg)}100%{transform:scale(1)}}',
    '#aiw-avatar.aiw-shake{animation:aiwShake .5s ease;}',
    '@keyframes aiwShake{0%,100%{transform:translateX(0)}20%{transform:translateX(-6px)}40%{transform:translateX(6px)}60%{transform:translateX(-4px)}80%{transform:translateX(4px)}}',
    '#aiw-avatar.aiw-invite{animation:aiwWiggle 1.1s ease-in-out;}',
    '@keyframes aiwWiggle{0%,100%{transform:rotate(0)}15%{transform:rotate(-12deg) scale(1.07)}35%{transform:rotate(10deg) scale(1.07)}55%{transform:rotate(-7deg)}75%{transform:rotate(5deg)}}',
    '.aiw-svg .aiw-eyes{transform-box:fill-box;transform-origin:center;animation:aiwBlinkEyes 5.2s ease-in-out infinite;}',
    '@keyframes aiwBlinkEyes{0%,90%,100%{transform:scaleY(1)}93%,96%{transform:scaleY(.12)}}',
    '.aiw-svg .aiw-antenna{animation:aiwAntenna 2.8s ease-in-out infinite;}',
    '@keyframes aiwAntenna{0%,100%{opacity:.25}50%{opacity:.7}}',
    '#aiw-avatar.aiw-thinking .aiw-eyes{animation:aiwScan .8s ease-in-out infinite;}',
    '@keyframes aiwScan{0%,100%{transform:translateX(-3px)}50%{transform:translateX(3px)}}',
    '#aiw-avatar.aiw-thinking .aiw-antenna{animation:aiwBlinkFast .45s ease-in-out infinite;}',
    '@keyframes aiwBlinkFast{0%,100%{opacity:.15}50%{opacity:.9}}',

    '#aiw-popup{position:fixed;width:min(370px,calc(100vw - 24px));height:min(540px,calc(100vh - 32px));',
    'background:rgba(6,12,24,.94);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);',
    'border:1px solid rgba(5,213,255,.28);border-radius:18px;z-index:99999;display:flex;flex-direction:column;overflow:hidden;',
    'box-shadow:0 24px 70px -12px rgba(0,0,0,.85),0 0 42px -8px rgba(5,213,255,.28);',
    'opacity:0;transform:translateY(16px) scale(.94);pointer-events:none;transition:opacity .26s ease,transform .38s cubic-bezier(.34,1.56,.64,1);}',
    '#aiw-popup.show{opacity:1;transform:none;pointer-events:auto;}',

    '#aiw-head{display:flex;align-items:center;gap:10px;padding:12px 14px;',
    'background:rgba(8,16,30,.9);border-bottom:1px solid rgba(5,213,255,.18);flex-shrink:0;}',
    '#aiw-head img{width:34px;height:34px;border-radius:50%;box-shadow:0 0 12px rgba(5,213,255,.55);}',
    '#aiw-head .aiw-title{flex:1;line-height:1.25;}',
    '#aiw-head .aiw-title b{display:block;font-size:.95rem;color:#e2e8ff;}',
    '#aiw-head .aiw-title span{font-size:.72rem;color:#8399c9;}',
    '.aiw-ibtn{width:28px;height:28px;border-radius:8px;border:1px solid rgba(5,213,255,.18);background:rgba(5,213,255,.06);',
    'color:#8399c9;cursor:pointer;display:flex;align-items:center;justify-content:center;padding:0;transition:all .2s;flex-shrink:0;}',
    '.aiw-ibtn:hover{color:#05d5ff;border-color:rgba(5,213,255,.45);background:rgba(5,213,255,.14);}',
    '.aiw-ibtn svg{width:14px;height:14px;}',

    '#aiw-body{flex:1;overflow-y:auto;padding:16px 14px;}',
    '#aiw-body::-webkit-scrollbar{width:6px;}',
    '#aiw-body::-webkit-scrollbar-track{background:rgba(5,213,255,.04);}',
    '#aiw-body::-webkit-scrollbar-thumb{background:rgba(5,213,255,.25);border-radius:3px;}',
    '.aiw-msg{display:flex;gap:9px;margin-bottom:14px;animation:aiwIn .45s cubic-bezier(.34,1.56,.64,1);}',
    '@keyframes aiwIn{from{opacity:0;transform:translateY(12px) scale(.96)}to{opacity:1;transform:none}}',
    '.aiw-msg .aiw-av{width:28px;height:28px;border-radius:50%;flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:.8rem;}',
    '.aiw-msg.user .aiw-av{background:rgba(217,70,239,.18);color:#d946ef;border:1px solid rgba(217,70,239,.4);}',
    '.aiw-msg.assistant .aiw-av{overflow:hidden;box-shadow:0 0 10px rgba(5,213,255,.4);}',
    '.aiw-msg.assistant .aiw-av img{width:100%;height:100%;}',
    '.aiw-msg .aiw-c{flex:1;min-width:0;}',
    '.aiw-msg .aiw-role{font-size:.68rem;color:#8399c9;margin-bottom:4px;}',
    '.aiw-msg .aiw-b{background:rgba(8,16,30,.75);border:1px solid rgba(5,213,255,.16);border-radius:12px;',
    'padding:10px 13px;font-size:.85rem;line-height:1.6;color:#e2e8ff;word-wrap:break-word;overflow-wrap:break-word;}',
    '.aiw-msg.user .aiw-b{border-color:rgba(217,70,239,.25);background:rgba(20,8,30,.6);}',
    '.aiw-b p{margin:0 0 6px;} .aiw-b p:last-child{margin:0;}',
    '.aiw-b strong{color:#fff;} .aiw-b em{color:#05d5ff;font-style:normal;}',
    '.aiw-b ul,.aiw-b ol{margin:4px 0 6px 18px;padding:0;} .aiw-b li{margin-bottom:3px;}',
    '.aiw-b a{color:#05d5ff;}',
    '.aiw-b code{background:rgba(5,213,255,.12);color:#05d5ff;padding:1px 5px;border-radius:4px;font-size:.85em;}',
    '.aiw-b pre{background:rgba(0,0,0,.4);padding:8px 10px;border-radius:8px;overflow-x:auto;margin:6px 0;}',
    '.aiw-b pre code{background:none;padding:0;color:#e2e8ff;}',

    '.aiw-typing{display:inline-flex;gap:4px;align-items:center;}',
    '.aiw-typing i{width:6px;height:6px;border-radius:50%;background:#05d5ff;animation:aiwBlink 1.2s infinite ease-in-out;}',
    '.aiw-typing i:nth-child(2){animation-delay:.2s;}',
    '.aiw-typing i:nth-child(3){animation-delay:.4s;}',
    '@keyframes aiwBlink{0%,80%,100%{opacity:.25;transform:translateY(0) scale(.85)}40%{opacity:1;transform:translateY(-4px) scale(1)}}',

    '#aiw-login{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;color:#8399c9;font-size:.88rem;padding:20px;text-align:center;}',
    '#aiw-login a{color:#05d5ff;text-decoration:none;border:1px solid rgba(5,213,255,.35);background:rgba(5,213,255,.08);',
    'padding:8px 20px;border-radius:18px;font-size:.88rem;transition:all .25s;}',
    '#aiw-login a:hover{background:rgba(5,213,255,.16);box-shadow:0 0 18px rgba(5,213,255,.3);}',

    '#aiw-input-row{display:flex;gap:8px;align-items:flex-end;padding:12px 14px;',
    'border-top:1px solid rgba(5,213,255,.18);background:rgba(8,16,30,.9);flex-shrink:0;}',
    '#aiw-input{flex:1;background:rgba(5,213,255,.05);border:1px solid rgba(5,213,255,.18);border-radius:12px;',
    'padding:9px 13px;color:#e2e8ff;font-size:.86rem;font-family:inherit;resize:none;max-height:96px;min-height:40px;',
    'outline:none;transition:border-color .2s,box-shadow .2s;}',
    '#aiw-input:focus{border-color:rgba(5,213,255,.6);box-shadow:0 0 14px rgba(5,213,255,.2);}',
    '#aiw-input::placeholder{color:#5a6f9e;}',
    '#aiw-send{width:40px;height:40px;border:none;border-radius:12px;cursor:pointer;flex-shrink:0;',
    'background:linear-gradient(135deg,#05d5ff,#0a98c0);color:#02060f;display:flex;align-items:center;justify-content:center;',
    'transition:all .2s;}',
    '#aiw-send:hover:not(:disabled){box-shadow:0 0 18px rgba(5,213,255,.55);}',
    '#aiw-send:disabled{opacity:.4;cursor:not-allowed;}',
    '#aiw-send.ready{animation:aiwPulseBtn 1.8s ease-in-out infinite;}',
    '@keyframes aiwPulseBtn{0%,100%{box-shadow:0 0 0 0 rgba(5,213,255,.45)}50%{box-shadow:0 0 0 9px rgba(5,213,255,0),0 0 16px rgba(5,213,255,.6)}}',
    '#aiw-send .aiw-spin{animation:aiwSpin .8s linear infinite;}',
    '@keyframes aiwSpin{to{transform:rotate(360deg)}}',
    '#aiw-send svg{width:16px;height:16px;}',
    '.aiw-svg .aiw-gaze{transform-box:fill-box;transform-origin:center;transition:transform .16s ease-out;}',
    '.aiw-svg .aiw-pupils{transform-box:fill-box;transform-origin:center;transition:transform .18s ease-out;}',
    '#aiw-avatar.aiw-listening .aiw-pupils{transform:scale(1.25);}',
    '#aiw-avatar .aiw-dot{position:absolute;left:50%;top:50%;width:5px;height:5px;border-radius:50%;pointer-events:none;}',
    '#aiw-avatar .aiw-badge{position:absolute;top:-3px;right:-3px;min-width:16px;height:16px;border-radius:8px;',
    'background:linear-gradient(135deg,#d946ef,#05d5ff);color:#02060f;font-size:.62rem;font-weight:700;',
    'display:flex;align-items:center;justify-content:center;padding:0 4px;z-index:3;',
    'box-shadow:0 0 12px rgba(217,70,239,.75);animation:aiwBadgePulse 2.2s ease-in-out .8s infinite;}',
    '#aiw-avatar .aiw-badge.aiw-badge-in{animation:aiwBadgePop .45s cubic-bezier(.34,1.8,.4,1),aiwBadgePulse 2.2s ease-in-out .8s infinite;}',
    '@keyframes aiwBadgePop{from{transform:scale(0)}60%{transform:scale(1.35)}to{transform:scale(1)}}',
    '@keyframes aiwBadgePulse{0%,100%{transform:scale(1)}50%{transform:scale(1.12)}}',
    '#aiw-avatar.aiw-snap{transition:right .45s cubic-bezier(.34,1.8,.4,1),bottom .45s cubic-bezier(.34,1.8,.4,1),transform .45s cubic-bezier(.34,1.8,.4,1),box-shadow .3s;}',
    '#aiw-avatar.aiw-spin-out{animation:aiwSpinOut .55s cubic-bezier(.45,.05,.55,.95);}',
    '@keyframes aiwSpinOut{to{transform:rotate(360deg) scale(1.05)}}',
    '.aiw-msg .aiw-b{transition:transform .2s ease,border-color .2s ease;}',
    '.aiw-msg:hover .aiw-b{transform:translateY(-2px);}',
    '.aiw-msg.assistant:hover .aiw-b{border-color:rgba(5,213,255,.38);}',
    '.aiw-msg.user:hover .aiw-b{border-color:rgba(217,70,239,.45);}',
    '#aiw-avatar .aiw-mag{position:relative;width:100%;height:100%;border-radius:50%;',
    'transition:transform .35s cubic-bezier(.34,1.8,.4,1);}',
    '#aiw-avatar .aiw-shine{position:absolute;inset:0;border-radius:50%;overflow:hidden;pointer-events:none;z-index:2;}',
    '#aiw-avatar .aiw-shine::after{content:"";position:absolute;top:-25%;left:-85%;width:55%;height:150%;',
    'transform:rotate(10deg);background:linear-gradient(105deg,transparent,rgba(255,255,255,.38),transparent);}',
    '#aiw-avatar:hover .aiw-shine::after{animation:aiwSweep .85s ease;}',
    '@keyframes aiwSweep{to{left:135%;}}',
    '#aiw-avatar .aiw-prog{position:absolute;inset:-8px;pointer-events:none;opacity:0;transition:opacity .3s;}',
    '#aiw-avatar.aiw-thinking .aiw-prog{opacity:1;}',
    '#aiw-avatar .aiw-prog circle{fill:none;stroke:#d946ef;stroke-width:2.5;stroke-linecap:round;',
    'stroke-dasharray:56 177;filter:drop-shadow(0 0 4px rgba(217,70,239,.8));}',
    '#aiw-avatar.aiw-thinking .aiw-prog circle{animation:aiwOrbit 1.1s linear infinite;}',
    '@keyframes aiwOrbit{from{stroke-dashoffset:0}to{stroke-dashoffset:-233}}',
    '.aiw-b.aiw-reveal{animation:aiwCurtain .65s cubic-bezier(.25,.9,.3,1) backwards;}',
    '@keyframes aiwCurtain{from{clip-path:inset(100% 0 0 0);transform:translateY(6px);opacity:.3;}',
    'to{clip-path:inset(0 0 0 0);transform:none;opacity:1;}}',
    '#aiw-popup.show #aiw-head{animation:aiwSlide .4s cubic-bezier(.34,1.56,.64,1) backwards;}',
    '#aiw-popup.show #aiw-body{animation:aiwSlide .45s cubic-bezier(.34,1.56,.64,1) .05s backwards;}',
    '#aiw-popup.show #aiw-input-row{animation:aiwSlide .5s cubic-bezier(.34,1.56,.64,1) .1s backwards;}',
    '@keyframes aiwSlide{from{opacity:0;transform:translateY(16px);}to{opacity:1;transform:none;}}',
    '#aiw-avatar.aiw-born{animation:aiwBorn .65s cubic-bezier(.34,1.8,.4,1) backwards;}',
    '@keyframes aiwBorn{from{transform:scale(0) rotate(-120deg);}60%{transform:scale(1.15) rotate(8deg);}to{transform:scale(1) rotate(0);}}',
    '@media (prefers-reduced-motion:reduce){#aiw-avatar,#aiw-avatar *,#aiw-popup,#aiw-popup *{animation:none!important;transition:none!important;}}'
  ].join('');

  var style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  /* ---------------- 内联 SVG 图标 ---------------- */
  var ICON = {
    send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg>',
    clear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
    full: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>',
    spin: '<svg class="aiw-spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-6.2-8.56"/></svg>'
  };

  /* ---------------- DOM 构建 ---------------- */
  var AVATAR_SVG = [
    '<svg class="aiw-svg" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">',
    '<defs>',
    '<radialGradient id="aiwBg" cx="50%" cy="42%" r="65%"><stop offset="0%" stop-color="#0e2242"/><stop offset="100%" stop-color="#04070f"/></radialGradient>',
    '<linearGradient id="aiwHead" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#eafcff"/><stop offset="55%" stop-color="#9adcf5"/><stop offset="100%" stop-color="#3aa7d8"/></linearGradient>',
    '<linearGradient id="aiwVisor" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#0b2b46"/><stop offset="100%" stop-color="#071a2e"/></linearGradient>',
    '<linearGradient id="aiwEar" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#67e3ff"/><stop offset="100%" stop-color="#1f9ed6"/></linearGradient>',
    '<filter id="aiwGlow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>',
    '<filter id="aiwSoft" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="3.5"/></filter>',
    '</defs>',
    '<circle cx="60" cy="60" r="58" fill="url(#aiwBg)"/>',
    '<circle cx="60" cy="60" r="57" fill="none" stroke="#05d5ff" stroke-opacity="0.55" stroke-width="1.6"/>',
    '<g stroke="#05d5ff" stroke-opacity="0.10" stroke-width="1"><path d="M4 44h112M4 76h112M44 4v112M76 4v112"/></g>',
    '<line x1="60" y1="22" x2="60" y2="33" stroke="#67e3ff" stroke-width="3" stroke-linecap="round"/>',
    '<circle class="aiw-antenna" cx="60" cy="16" r="8" fill="#05d5ff" opacity="0.35" filter="url(#aiwSoft)"/>',
    '<circle cx="60" cy="16" r="4.5" fill="#05d5ff" filter="url(#aiwGlow)"/>',
    '<rect x="15" y="52" width="10" height="20" rx="5" fill="url(#aiwEar)"/>',
    '<rect x="95" y="52" width="10" height="20" rx="5" fill="url(#aiwEar)"/>',
    '<rect x="26" y="32" width="68" height="58" rx="20" fill="url(#aiwHead)" stroke="#dff7ff" stroke-width="1.2"/>',
    '<rect x="33" y="44" width="54" height="32" rx="14" fill="url(#aiwVisor)"/>',
    '<g class="aiw-eyes">',
    '<g class="aiw-gaze"><g class="aiw-pupils">',
    '<circle class="aiw-eye" cx="48" cy="60" r="6.2" fill="#05d5ff" filter="url(#aiwGlow)"/>',
    '<circle class="aiw-eye" cx="72" cy="60" r="6.2" fill="#05d5ff" filter="url(#aiwGlow)"/>',
    '<circle cx="46.2" cy="57.8" r="1.8" fill="#eaffff"/>',
    '<circle cx="70.2" cy="57.8" r="1.8" fill="#eaffff"/>',
    '</g></g>',
    '</g>',
    '<path d="M53 69 q7 5 14 0" stroke="#05d5ff" stroke-width="2.4" fill="none" stroke-linecap="round" filter="url(#aiwGlow)"/>',
    '<circle cx="37" cy="69" r="2.4" fill="#d946ef" opacity="0.75"/>',
    '<circle cx="83" cy="69" r="2.4" fill="#d946ef" opacity="0.75"/>',
    '<path d="M48 83 h24" stroke="#9adcf5" stroke-width="2" stroke-linecap="round" opacity="0.5"/>',
    '</svg>'
  ].join('');

  var avatar = document.createElement('div');
  avatar.id = 'aiw-avatar';
  avatar.title = 'AI 助手（单击问答 / 双击全屏 / 可拖动）';
  // 磁吸外壳 mag > 头像 SVG + 光泽层；prog 为思考时环绕的进度弧
  avatar.innerHTML = '<div class="aiw-mag">' + AVATAR_SVG + '<span class="aiw-shine"></span></div>' +
    '<svg class="aiw-prog" viewBox="0 0 80 80"><circle cx="40" cy="40" r="37"/></svg>';
  document.body.appendChild(avatar);
  // 页面加载时的"出生"弹入动画
  avatar.classList.add('aiw-born');
  setTimeout(function () { avatar.classList.remove('aiw-born'); }, 700);

  var popup = document.createElement('div');
  popup.id = 'aiw-popup';
  popup.innerHTML =
    '<div id="aiw-head">' +
      '<img src="' + AVATAR_SRC + '" alt="AI">' +
      '<div class="aiw-title"><b>AI 数据助手</b><span>人口与经济问答</span></div>' +
      '<button class="aiw-ibtn" id="aiw-clear" title="清空对话">' + ICON.clear + '</button>' +
      '<button class="aiw-ibtn" id="aiw-full" title="全屏对话页">' + ICON.full + '</button>' +
      '<button class="aiw-ibtn" id="aiw-close" title="收起">' + ICON.close + '</button>' +
    '</div>' +
    '<div id="aiw-body"></div>' +
    '<div id="aiw-login" style="display:none;">' +
      '<div>登录后即可与 AI 助手对话</div>' +
      '<a href="/login.html">前往登录</a>' +
    '</div>' +
    '<div id="aiw-input-row">' +
      '<textarea id="aiw-input" rows="1" placeholder="问我人口 / 经济数据问题…" maxlength="2000"></textarea>' +
      '<button id="aiw-send" title="发送">' + ICON.send + '</button>' +
    '</div>';
  document.body.appendChild(popup);

  var body = popup.querySelector('#aiw-body');
  var loginBox = popup.querySelector('#aiw-login');
  var input = popup.querySelector('#aiw-input');
  var sendBtn = popup.querySelector('#aiw-send');
  var sending = false;
  var greeted = false;

  /* ---------------- 位置记忆 ---------------- */
  function clampPos(right, bottom) {
    var s = avatar.offsetWidth || 64;
    right = Math.max(6, Math.min(right, window.innerWidth - s - 6));
    bottom = Math.max(6, Math.min(bottom, window.innerHeight - s - 6));
    return { right: right, bottom: bottom };
  }
  function savePos() {
    var cs = getComputedStyle(avatar);
    var pos = {
      right: Math.round(parseFloat(cs.right)),
      bottom: Math.round(parseFloat(cs.bottom))
    };
    try { localStorage.setItem(POS_KEY, JSON.stringify(pos)); } catch (e) {}
  }
  (function restorePos() {
    try {
      var pos = JSON.parse(localStorage.getItem(POS_KEY) || 'null');
      if (pos && typeof pos.right === 'number') {
        var c = clampPos(pos.right, pos.bottom);
        avatar.style.right = c.right + 'px';
        avatar.style.bottom = c.bottom + 'px';
      }
    } catch (e) {}
  })();
  window.addEventListener('resize', function () {
    var cs = getComputedStyle(avatar);
    var c = clampPos(parseFloat(cs.right), parseFloat(cs.bottom));
    avatar.style.right = c.right + 'px';
    avatar.style.bottom = c.bottom + 'px';
    if (popup.classList.contains('show')) {
      if (popupPos) applyFreePopupPos();
      else placePopup();
    }
  });

  /* ---------------- 拖曳 + 单/双击 ---------------- */
  var drag = null;
  var lastTap = 0;
  var singleTimer = null;

  avatar.addEventListener('pointerdown', function (e) {
    if (e.button !== 0) return;
    var cs = getComputedStyle(avatar);
    drag = {
      sx: e.clientX, sy: e.clientY,
      or: parseFloat(cs.right), ob: parseFloat(cs.bottom),
      moved: false
    };
    try { avatar.setPointerCapture(e.pointerId); } catch (err) {}
  });

  avatar.addEventListener('pointermove', function (e) {
    if (!drag) return;
    var dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (!drag.moved && Math.hypot(dx, dy) < 6) return;
    if (!drag.moved) {
      drag.moved = true;
      avatar.classList.add('dragging');
      hidePopup(); // 拖曳时收起小窗，避免遮挡
    }
    var c = clampPos(drag.or - dx, drag.ob - dy);
    avatar.style.right = c.right + 'px';
    avatar.style.bottom = c.bottom + 'px';
  });

  avatar.addEventListener('pointerup', function (e) {
    if (!drag) return;
    var wasDrag = drag.moved;
    drag = null;
    avatar.classList.remove('dragging');
    if (wasDrag) { savePos(); return; }
    handleTap();
  });
  avatar.addEventListener('pointercancel', function () {
    drag = null;
    avatar.classList.remove('dragging');
  });

  function handleTap() {
    var now = Date.now();
    if (now - lastTap < 320) {
      // 双击：全屏对话页
      if (singleTimer) { clearTimeout(singleTimer); singleTimer = null; }
      lastTap = 0;
      hidePopup();
      markUsed();
      avatar.classList.add('aiw-spin-out');
      setTimeout(function () { avatar.classList.remove('aiw-spin-out'); }, 600);
      window.open(FULL_URL, '_blank');
    } else {
      // 可能是单击：延迟确认，等待第二次点击
      lastTap = now;
      singleTimer = setTimeout(function () {
        singleTimer = null;
        togglePopup();
      }, 320);
    }
  }

  /* ---------------- 小窗开合 ---------------- */
  // 小窗位置记忆（用户拖动过的位置），null 表示停靠在悬浮球旁
  var popupPos = null;
  try { popupPos = JSON.parse(localStorage.getItem(POPUP_POS_KEY) || 'null'); } catch (e) {}

  // 停靠定位：弹窗一角"咬合"头像一角（重叠 12px），头像永远压在弹窗上层。
  // 优先按用户要求：弹窗出现在头像右下方；空间不足时按 上/下 x 左/右 四象限自动翻转。
  function placePopup() {
    var ar = avatar.getBoundingClientRect();
    var pw = popup.offsetWidth, ph = popup.offsetHeight;
    var m = 10, bite = 12;
    var left = ar.right - bite;       // 弹窗左上角咬合头像右下角
    var top = ar.bottom - bite;
    if (left + pw > window.innerWidth - m) {
      left = ar.left - pw + bite;     // 右侧放不下：弹窗右上角咬合头像左下角
    }
    if (top + ph > window.innerHeight - m) {
      top = ar.top - ph + bite;       // 下方放不下：弹窗移到头像上方
    }
    left = Math.max(m, Math.min(left, window.innerWidth - pw - m));
    top = Math.max(m, Math.min(top, window.innerHeight - ph - m));
    popup.style.left = left + 'px';
    popup.style.top = top + 'px';
  }

  // 打开时头像朝弹窗方向"顺势"让位的弹跳动画
  function nudgeToward() {
    if (!avatar.animate) return;
    var ar = avatar.getBoundingClientRect();
    var pr = popup.getBoundingClientRect();
    var dx = pr.left + pr.width / 2 >= ar.left + ar.width / 2 ? 7 : -7;
    var dy = pr.top + pr.height / 2 >= ar.top + ar.height / 2 ? 7 : -7;
    avatar.animate([
      { transform: 'translate(0,0)' },
      { transform: 'translate(' + dx + 'px,' + dy + 'px) scale(1.07)', offset: .5 },
      { transform: 'translate(0,0)' }
    ], { duration: 460, easing: 'cubic-bezier(.34,1.56,.64,1)' });
  }

  // 恢复用户拖动过的自由位置（带屏幕边界约束）
  function applyFreePopupPos() {
    if (!popupPos) return false;
    var pw = popup.offsetWidth, ph = popup.offsetHeight;
    var l = Math.max(6, Math.min(popupPos.left, window.innerWidth - pw - 6));
    var t = Math.max(6, Math.min(popupPos.top, window.innerHeight - ph - 6));
    popup.style.left = l + 'px';
    popup.style.top = t + 'px';
    return true;
  }
  var used = false;
  function markUsed() { used = true; }
  function bounceInvite() {
    avatar.classList.add('aiw-invite');
    setTimeout(function () { avatar.classList.remove('aiw-invite'); }, 1150);
  }
  function spawnRing() {
    var r = document.createElement('span');
    r.className = 'aiw-ring';
    avatar.appendChild(r);
    setTimeout(function () { r.remove(); }, 700);
  }
  function spawnDots() {
    var colors = ['#05d5ff', '#d946ef', '#9adcf5', '#67e3ff'];
    for (var i = 0; i < 8; i++) {
      (function (idx) {
        var d = document.createElement('span');
        d.className = 'aiw-dot';
        d.style.background = colors[idx % colors.length];
        avatar.appendChild(d);
        var ang = Math.PI * 2 * idx / 8 + Math.random() * 0.5;
        var dist = 34 + Math.random() * 26;
        var tx = Math.cos(ang) * dist, ty = Math.sin(ang) * dist;
        if (d.animate) {
          d.animate([
            { transform: 'translate(-50%,-50%) scale(1)', opacity: 1 },
            { transform: 'translate(calc(-50% + ' + tx + 'px),calc(-50% + ' + ty + 'px)) scale(.2)', opacity: 0 }
          ], { duration: 520 + Math.random() * 180, easing: 'cubic-bezier(.2,.7,.3,1)' })
            .onfinish = function () { d.remove(); };
        } else { setTimeout(function () { d.remove(); }, 650); }
      })(i);
    }
  }
  var badgeCount = 0;
  function showBadge() {
    badgeCount++;
    var b = avatar.querySelector('.aiw-badge');
    if (!b) {
      b = document.createElement('span');
      b.className = 'aiw-badge';
      avatar.appendChild(b);
    }
    b.textContent = badgeCount;
    // 重触发弹跳动画
    b.classList.remove('aiw-badge-in');
    void b.offsetWidth;
    b.classList.add('aiw-badge-in');
  }
  function snapToEdge() {
    var cs = getComputedStyle(avatar);
    var s = avatar.offsetWidth || 64;
    var r = parseFloat(cs.right), b = parseFloat(cs.bottom);
    var maxR = window.innerWidth - s - 6, maxB = window.innerHeight - s - 6;
    var nr = r, nb = b;
    if (r < 40) nr = 6; else if (r > maxR - 34) nr = maxR;
    if (b < 40) nb = 6; else if (b > maxB - 34) nb = maxB;
    if (nr === r && nb === b) { savePos(); return; }
    avatar.classList.add('aiw-snap');
    avatar.style.right = nr + 'px';
    avatar.style.bottom = nb + 'px';
    setTimeout(function () {
      avatar.classList.remove('aiw-snap');
      savePos();
    }, 470);
  }
  function showPopup() {
    if (!greeted) greet();
    popup.classList.add('show');
    if (applyFreePopupPos()) {
      avatar.classList.remove('aiw-dock-top');  // 自由模式：弹窗不与头像重叠
    } else {
      placePopup();
      avatar.classList.add('aiw-dock-top');     // 停靠模式：头像压住弹窗角、始终可见
      nudgeToward();
    }
    spawnRing();
    spawnDots();
    var badge = avatar.querySelector('.aiw-badge');
    if (badge) badge.remove();
    badgeCount = 0;
    markUsed();
    setTimeout(function () { input.focus(); }, 250);
  }
  function hidePopup() { popup.classList.remove('show'); avatar.classList.remove('aiw-dock-top'); }
  function togglePopup() {
    if (popup.classList.contains('show')) hidePopup();
    else showPopup();
  }

  // 点击外部区域收起
  document.addEventListener('pointerdown', function (e) {
    if (!popup.classList.contains('show')) return;
    if (popup.contains(e.target) || avatar.contains(e.target)) return;
    hidePopup();
  });
  // Esc 收起
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') hidePopup();
  });

  popup.querySelector('#aiw-close').addEventListener('click', hidePopup);
  popup.querySelector('#aiw-full').addEventListener('click', function () {
    hidePopup();
    window.open(FULL_URL, '_blank');
  });

  // ---- 小窗拖动：按住头部拖到任意位置（记忆位置）；双击头部回到悬浮球旁 ----
  var headEl = popup.querySelector('#aiw-head');
  var pdrag = null;
  headEl.title = '按住拖动小窗 · 双击回到悬浮球旁';
  headEl.addEventListener('pointerdown', function (e) {
    if (e.button !== 0 || e.target.closest('.aiw-ibtn')) return;
    var cs = getComputedStyle(popup);
    pdrag = { sx: e.clientX, sy: e.clientY, l: parseFloat(cs.left), t: parseFloat(cs.top) };
    try { headEl.setPointerCapture(e.pointerId); } catch (err) {}
    headEl.classList.add('aiw-head-dragging');
  });
  headEl.addEventListener('pointermove', function (e) {
    if (!pdrag) return;
    var nl = pdrag.l + (e.clientX - pdrag.sx);
    var nt = pdrag.t + (e.clientY - pdrag.sy);
    popup.style.left = Math.max(6, Math.min(nl, window.innerWidth - popup.offsetWidth - 6)) + 'px';
    popup.style.top = Math.max(6, Math.min(nt, window.innerHeight - popup.offsetHeight - 6)) + 'px';
  });
  function endPopupDrag(e) {
    if (!pdrag) return;
    var moved = Math.hypot(e.clientX - pdrag.sx, e.clientY - pdrag.sy) > 4;
    pdrag = null;
    headEl.classList.remove('aiw-head-dragging');
    if (moved) {
      popupPos = { left: parseInt(popup.style.left, 10) || 0, top: parseInt(popup.style.top, 10) || 0 };
      try { localStorage.setItem(POPUP_POS_KEY, JSON.stringify(popupPos)); } catch (err) {}
      avatar.classList.remove('aiw-dock-top');
    }
  }
  headEl.addEventListener('pointerup', endPopupDrag);
  headEl.addEventListener('pointercancel', endPopupDrag);
  headEl.addEventListener('dblclick', function (e) {
    if (e.target.closest('.aiw-ibtn')) return;
    popupPos = null;
    try { localStorage.removeItem(POPUP_POS_KEY); } catch (err) {}
    placePopup();
    avatar.classList.add('aiw-dock-top');
    nudgeToward();
  });

  /* ---------------- Markdown 渲染（安全转义后） ---------------- */
  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function renderMarkdown(text) {
    var t = escapeHtml(text);
    t = t.replace(/```([\s\S]*?)```/g, function (_, c) {
      return '<pre><code>' + c.replace(/^\n/, '') + '</code></pre>';
    });
    t = t.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    t = t.replace(/__([^_]+)__/g, '<strong>$1</strong>');
    t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    t = t.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');
    t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]*)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');

    var lines = t.split(/\n/), out = [], list = null, para = [];
    function flushPara() { if (para.length) { out.push('<p>' + para.join('<br>') + '</p>'); para = []; } }
    function closeList() { if (list) { out.push(list === 'ul' ? '</ul>' : '</ol>'); list = null; } }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      if (!line) { flushPara(); closeList(); continue; }
      var ul = line.match(/^[-*]\s+(.*)$/);
      var ol = line.match(/^\d+\.\s+(.*)$/);
      if (ul) {
        flushPara();
        if (list !== 'ul') { closeList(); out.push('<ul>'); list = 'ul'; }
        out.push('<li>' + ul[1] + '</li>');
      } else if (ol) {
        flushPara();
        if (list !== 'ol') { closeList(); out.push('<ol>'); list = 'ol'; }
        out.push('<li>' + ol[1] + '</li>');
      } else { closeList(); para.push(line); }
    }
    flushPara(); closeList();
    return out.join('');
  }

  /* ---------------- 消息 ---------------- */
  function addMsg(role, content, raw) {
    var div = document.createElement('div');
    div.className = 'aiw-msg ' + role;
    var avatarHtml = role === 'user'
      ? '<div class="aiw-av"><i style="font-style:normal;font-weight:700;">我</i></div>'
      : '<div class="aiw-av"><img src="' + AVATAR_SRC + '" alt="AI"></div>';
    var inner = raw ? content : renderMarkdown(content);
    div.innerHTML = avatarHtml +
      '<div class="aiw-c"><div class="aiw-role">' +
        (role === 'user' ? '你' : 'AI 助手') +
      '</div><div class="aiw-b">' + inner + '</div></div>';
    if (role === 'assistant' && !raw) {
      div.querySelector('.aiw-b').classList.add('aiw-reveal');
    }
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
    return div;
  }
  var TYPING = '<span class="aiw-typing"><i></i><i></i><i></i></span>';

  function greet() {
    greeted = true;
    var auth = getAuth();
    if (!auth) {
      body.style.display = 'none';
      popup.querySelector('#aiw-input-row').style.display = 'none';
      loginBox.style.display = 'flex';
      return;
    }
    body.style.display = '';
    popup.querySelector('#aiw-input-row').style.display = '';
    loginBox.style.display = 'none';
    if (body.children.length) return; // 本页已开场，避免重复
    var t = addMsg('assistant', TYPING, true);
    fetch(API.AI.CONFIG, { headers: { 'Authorization': 'Bearer ' + auth.token } })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        var gb = t.querySelector('.aiw-b');
        gb.innerHTML = renderMarkdown(
          (res && res.data && res.data.greeting) || '你好！请问有什么可以帮你？'
        );
        gb.classList.add('aiw-reveal');
        body.scrollTop = body.scrollHeight;
      })
      .catch(function () {
        var gb = t.querySelector('.aiw-b');
        gb.innerHTML = renderMarkdown('你好！请问有什么可以帮你？');
        gb.classList.add('aiw-reveal');
      });
  }

  /* ---------------- 发送 ---------------- */
  function send() {
    var auth = getAuth();
    if (!auth) { greet(); return; }
    var text = input.value.trim();
    if (!text || sending) return;
    sending = true;
    sendBtn.disabled = true;
    sendBtn.classList.remove('ready');
    sendBtn.innerHTML = ICON.spin;
    avatar.classList.add('aiw-thinking');
    input.value = '';
    autoGrow();
    addMsg('user', text);
    var t = addMsg('assistant', TYPING, true);

    fetch(API.AI.CHAT, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + auth.token
      },
      body: JSON.stringify({ message: text, reset: false })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        t.remove();
        if (data && data.code === 200 && data.data && data.data.reply) {
          addMsg('assistant', data.data.reply);
          avatar.classList.add('aiw-happy');
          setTimeout(function () { avatar.classList.remove('aiw-happy'); }, 750);
          if (!popup.classList.contains('show')) showBadge();
        } else {
          addMsg('assistant', '**[出错]** ' + ((data && data.msg) || '请求失败'));
          avatar.classList.add('aiw-shake');
          setTimeout(function () { avatar.classList.remove('aiw-shake'); }, 550);
        }
      })
      .catch(function () {
        t.remove();
        addMsg('assistant', '**[出错]** 网络错误，请稍后重试');
      })
      .finally(function () {
        sending = false;
        sendBtn.disabled = false;
        sendBtn.innerHTML = ICON.send;
        avatar.classList.remove('aiw-thinking');
        refreshReady();
        input.focus();
      });
  }

  sendBtn.addEventListener('click', send);
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  });
  function refreshReady() {
    sendBtn.classList.toggle('ready', input.value.trim().length > 0 && !sending);
  }
  function autoGrow() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 96) + 'px';
  }
  var listenTimer = null;
  input.addEventListener('input', function () {
    autoGrow();
    refreshReady();
    avatar.classList.add('aiw-listening');
    clearTimeout(listenTimer);
    listenTimer = setTimeout(function () { avatar.classList.remove('aiw-listening'); }, 1200);
  });

  /* ---------------- 清空 ---------------- */
  popup.querySelector('#aiw-clear').addEventListener('click', function () {
    var auth = getAuth();
    if (!auth) return;
    try {
      fetch(API.AI.CLEAR_HISTORY, {
        method: 'DELETE',
        headers: { 'Authorization': 'Bearer ' + auth.token }
      });
    } catch (e) {}
    body.innerHTML = '';
    greet();
  });

  var gaze = avatar.querySelector('.aiw-gaze');
  var mag = avatar.querySelector('.aiw-mag');
  if (gaze) {
    var gazeQueued = false;
    document.addEventListener('pointermove', function (e) {
      if (gazeQueued) return;
      gazeQueued = true;
      requestAnimationFrame(function () {
        gazeQueued = false;
        var rect = avatar.getBoundingClientRect();
        var dx = e.clientX - (rect.left + rect.width / 2);
        var dy = e.clientY - (rect.top + rect.height / 2);
        var dist = Math.hypot(dx, dy) || 1;
        var k = dist < 90 ? dist / 90 : 1;
        gaze.style.transform = 'translate(' + (dx / dist * 2.6 * k).toFixed(2) + 'px,' + (dy / dist * 2.6 * k).toFixed(2) + 'px)';
        // 磁吸倾斜：光标靠近时头像整体微微迎向光标
        if (mag) {
          var near = dist < 130 && !drag && !popup.classList.contains('show');
          mag.style.transform = near
            ? 'translate(' + (dx / dist * 5 * ((130 - dist) / 130)).toFixed(2) + 'px,' +
              (dy / dist * 5 * ((130 - dist) / 130)).toFixed(2) + 'px)'
            : '';
        }
      });
    }, { passive: true });
  }

  setTimeout(function () { if (!used) bounceInvite(); }, 25000);
  setTimeout(function () { if (!used && !popup.classList.contains('show')) bounceInvite(); }, 90000);
})();
