// 방문 통계: 페이지가 열릴 때 주소와 '어디서 왔는지'를 알리고, 떠날 때 머문 시간을 알린다.
// 쿠키나 브라우저 저장소를 쓰지 않는다. 실패해도 사이트 이용에는 영향이 없도록 모든 오류를 조용히 넘긴다.
(function () {
  try {
    if (!window.fetch || !navigator.sendBeacon) return;
    var id = null;          // 서버가 이 방문 기록에 붙여 준 번호
    var total = 0;          // 화면이 실제로 보인 시간(밀리초)
    var since = document.visibilityState === "visible" ? Date.now() : 0;

    fetch("/api/hit", {
      method: "POST",
      keepalive: true,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: location.pathname, ref: document.referrer }),
    })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { id = d && d.id; })
      .catch(function () {});

    function pause() {
      if (since) { total += Date.now() - since; since = 0; }
    }
    function report() {
      pause();
      var seconds = Math.round(total / 1000);
      if (id && seconds > 0) navigator.sendBeacon("/api/hit/leave", JSON.stringify({ id: id, seconds: seconds }));
    }
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "hidden") report();
      else if (!since) since = Date.now();
    });
    window.addEventListener("pagehide", report);
  } catch (e) { /* 통계는 없어도 된다 */ }
})();
