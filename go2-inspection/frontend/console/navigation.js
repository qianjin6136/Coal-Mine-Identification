'use strict';

// 导航顺序、图标、面包屑和页面渲染共用一份配置。
const pages = {
  overview: { title: '运行总览', draw: overview },
  monitor: { title: '实时监控', draw: monitor },
  motion: { title: '运动与导航', draw: motion },
  model: {
    title: '点云建模',
    icon: 'cube',
    draw: () => '<point-cloud class="glass panel cloud-panel"></point-cloud>',
  },
  tasks: { title: '巡检任务', draw: tasks },
  maintenance: { title: '设备运维', draw: upkeep },
  data: { title: '数据管理', draw: dataPage },
};

function selectNav() {
  document
    .querySelectorAll('nav button')
    .forEach((b) => b.setAttribute('aria-current', b.dataset.page === page ? 'page' : 'false'));
}
function render() {
  endDrive('面板更新');
  $('breadcrumb').textContent = pages[page].title;
  selectNav();
  $('content').dataset.view = page;
  $('content').innerHTML = (liveMode && patrol.views[page] || pages[page].draw)();
  styleHeadings();
  paintBeats();
  placeNav();
  updateControl();
  chart();
  map();
  bindVideo();
  if (liveMode) {
    refreshLive();
    patrol.mount();
  }
}
function placeNav(animate = false) {
  const active = document.querySelector('nav [aria-current="page"]');
  const glider = $('nav-glider');
  const nav = glider.parentElement;
  if (!active) return;
  const r = active.getBoundingClientRect(),
    p = nav.getBoundingClientRect(),
    previous = glider.getBoundingClientRect();
  const originX = p.left - nav.scrollLeft,
    originY = p.top - nav.scrollTop;
  const start = {
    left: previous.left - originX,
    right: previous.right - originX,
    top: previous.top - originY,
    bottom: previous.bottom - originY,
  };
  const end = {
    left: r.left - originX + 2,
    right: r.right - originX - 2,
    top: r.top - originY + 1,
    bottom: r.bottom - originY - 1,
  };
  if (navTarget && Object.keys(end).every((side) => Math.abs(end[side] - navTarget[side]) < 0.5)) return;
  navTarget = end;
  const deltaX = (end.left + end.right - start.left - start.right) / 2;
  const deltaY = (end.top + end.bottom - start.top - start.bottom) / 2;
  const horizontal = Math.abs(deltaX) > Math.abs(deltaY);
  const direction = horizontal ? deltaX : deltaY;
  function shape(lead, trail, offset, easing) {
    const together = (lead + trail) / 2;
    const near = direction >= 0 ? trail : lead,
      far = direction >= 0 ? lead : trail;
    const edge = (side, amount) => start[side] + (end[side] - start[side]) * amount;
    const left = edge('left', horizontal ? near : together),
      right = edge('right', horizontal ? far : together);
    const top = edge('top', horizontal ? together : near),
      bottom = edge('bottom', horizontal ? together : far);
    return {
      transform: `translate3d(${left}px,${top}px,0)`,
      width: right - left + 'px',
      height: bottom - top + 'px',
      offset,
      easing,
    };
  }
  navAnimation?.cancel();
  const rest = shape(1, 1, 1, 'linear');
  Object.assign(glider.style, { width: rest.width, height: rest.height, transform: rest.transform });
  if (!animate || !previous.width || Math.abs(direction) < 2 || !glider.animate) return;
  // The leading edge reaches the next row while the trailing edge still grips the old row.
  const reach = Math.min(0.93, (horizontal ? 94 : 64) / Math.abs(direction));
  const recoil = Math.min(0.055, 2.5 / Math.abs(direction));
  function ease(progress) {
    const t = Math.max(0, Math.min(1, progress));
    return t * t * (3 - 2 * t);
  }
  const frames = Array.from({ length: 21 }, (_, i) => {
    const t = i / 20;
    const lead = ease(t / 0.48);
    const catchUp = ease((t - 0.23) / 0.64);
    const settle = t > 0.87 ? recoil * Math.sin((Math.PI * (t - 0.87)) / 0.13) : 0;
    return shape(lead, Math.max(lead - reach, catchUp + settle), t, 'linear');
  });
  navAnimation = glider.animate(frames, { duration: Math.abs(direction) > 150 ? 440 : 390 });
  return navAnimation;
}
function go(next) {
  if (next === page) return navigation;
  endDrive('已切换页面');
  const request = ++navRequest;
  const content = $('content');
  pageAnimation?.cancel();
  if (!content.inert) rememberVideo();
  const dir = Object.keys(pages).indexOf(next) > Object.keys(pages).indexOf(page) ? 1 : -1;
  page = next;
  selectNav();
  const animation = placeNav(true);
  const active = document.querySelector('nav [aria-current=page]');
  const nav = active.parentElement;
  if (nav.scrollWidth > nav.clientWidth)
    nav.scrollTo({
      left: active.offsetLeft - (nav.clientWidth - active.clientWidth) / 2,
      behavior: reduced.matches ? 'instant' : 'smooth',
    });
  const openPage = () => {
    if (request !== navRequest) return;
    pageAnimation?.cancel();
    render();
    content.inert = false;
    window.scrollTo(0, 0);
    animateIn(dir);
  };
  if (!reduced.matches && animation) {
    pageAnimation = content.animate(
      [
        { opacity: 1, transform: 'none' },
        { opacity: 0.12, transform: 'translateY(' + -10 * dir + 'px)' },
      ],
      {
        duration: 185,
        delay: animation.effect.getTiming().duration - 190,
        easing: 'ease-in',
        fill: 'forwards',
      },
    );
  }
  if (animation) {
    content.inert = true;
    navigation = animation.finished.then(openPage, openPage);
  } else {
    openPage();
    navigation = Promise.resolve();
  }
  return navigation;
}

function animateIn(dir = 1) {
  if (reduced.matches) return;
  const sections = document.querySelectorAll('#content .glass');
  sections.forEach((panel, i) => {
    panel.animate(
      [
        { opacity: 0.15, transform: 'translate3d(0,' + dir * 15 + 'px,0) scale(.989)' },
        { opacity: 1, transform: 'none' },
      ],
      {
        duration: 335,
        delay: Math.min(i, 5) * 35,
        fill: 'backwards',
        easing: 'cubic-bezier(.18,.74,.18,1)',
      },
    );
  });
  $('breadcrumb').animate(
    [
      { opacity: 0, transform: 'translateY(' + dir * 6 + 'px)' },
      { opacity: 1, transform: 'none' },
    ],
    { duration: 260 },
  );
}
function expandTone(node) {
  if (!reduced.matches && node)
    node.animate(
      [
        { opacity: 0.45, transform: 'translateY(5px)' },
        { opacity: 1, transform: 'none' },
      ],
      { duration: 220, easing: 'ease-out' },
    );
}
function styleHeadings() {
  document.querySelectorAll('.panel-head h2:not(:has(svg))').forEach((el) => {
    const name = el.textContent;
    const k =
      {
        传感器状态: 'wave',
        任务归档: 'tasks',
        运动控制: 'motion',
        定位导航: 'pin',
        关节状态: 'speed',
        任务回执: 'tasks',
        通信监测: 'antenna',
        运行日志: 'tasks',
        异常记录: 'alert',
        本机存储: 'data',
        断网补传演练: 'antenna',
        历史截图: 'lens',
      }[name] || 'route';
    el.insertAdjacentHTML('afterbegin', icon(k, 21));
  });
}
