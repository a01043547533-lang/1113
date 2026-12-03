// 가이드 글의 '공유하기' 단추. 휴대폰에서는 기기의 공유 창(카카오톡·문자 등)을 열고, 안 되면 주소를 복사한다.
document.addEventListener("click", async function (e) {
  var b = e.target.closest("[data-share]");
  if (!b) return;
  var url = location.href.split("#")[0];
  var label = b.textContent;
  try {
    if (navigator.share) { await navigator.share({ title: document.title, url: url }); return; }
    await navigator.clipboard.writeText(url);
    b.textContent = "주소를 복사했어요";
    setTimeout(function () { b.textContent = label; }, 2500);
  } catch (err) {
    if (err && err.name === "AbortError") return;   // 공유 창을 그냥 닫은 경우
    window.prompt("아래 주소를 복사해 보내세요", url);
  }
});
