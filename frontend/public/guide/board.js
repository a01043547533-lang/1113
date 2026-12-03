// 가이드 게시판: 올린 날과 다음 날(한국 시간)이 지난 글의 '새 글' 표시를 지운다.
// 게시판 페이지는 글을 올리거나 고칠 때만 새로 만들어져서, 날짜가 지나도 표시가 그대로 남기 때문이다.
(() => {
  const now = Date.now();
  document.querySelectorAll(".g-new[data-date]").forEach((el) => {
    const t = Date.parse(`${el.dataset.date}T00:00:00+09:00`);
    if (!(now - t >= 0 && now - t < 2 * 864e5)) el.remove();
  });
})();
