/* Lets a classic script use the generated client of the API (curodav-api.js, an ES module): `const api = CurodavApi.open("sound")`,
   then `await api.musicLibrary()`. The module is fetched on the first call. canon: 23. Spheres and the ecosystem */
(function () {
  "use strict";
  const source = document.currentScript.dataset.client;
  let module = null;
  const load = () => (module ||= import(source).catch((e) => { module = null; throw e; }));
  window.CurodavApi = {
    open(app, options) {
      let client = null;
      const ready = async () => (client ||= new (await load()).CurodavApi({ app, ...options }));
      return new Proxy({}, { get: (_, name) => (name === "then" ? undefined : async (...args) => (await ready())[name](...args)) });
    },
  };
})();
