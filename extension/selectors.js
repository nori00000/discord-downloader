// Discord DOM 변경 시 이 파일을 갱신하고 VERSION을 올립니다.
var SELECTOR_VERSION = '2026-12-16.2';
var SELECTORS = Object.freeze({
  scroller: '[data-list-id="chat-messages"], [class*="scrollerInner"]',
  message: '[id^="chat-messages-"]',
  author: '[class*="username"], [data-author-name]',
  body: '[id^="message-content-"], [class*="messageContent"]',
  time: 'time[datetime]',
  reply: '[class*="repliedMessage"]',
  edited: '[class*="edited"], [aria-label*="수정됨"], [aria-label*="edited"]',
  attachment: 'a[href*="cdn.discordapp.com/attachments/"], a[href*="media.discordapp.net/attachments/"]',
  image: 'img[src*="cdn.discordapp.com/attachments/"], img[src*="media.discordapp.net/attachments/"]',
  beginning: '[class*="welcomeMessage"], [data-evidence-beginning="true"]'
});
