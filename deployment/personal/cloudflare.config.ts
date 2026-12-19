import {defineConfig,triggers} from "cf/config"
export default defineConfig({
 worker: {
 name:"tn-personal-journal",
 compatibilityDate:"2026-06-01",
 workersDev:false,
 previewUrls:false,
 assets:{notFoundHandling:"single-page-application"},
 triggers:["","timeline*","decisions*","research*","admin/*","positions*","assets*","daily*","dashboard*","settings*","strategies*","login*","register*","static/*","logo*"].map(path=>triggers.fetch({pattern:"tn.101465.xyz/"+path,zone:"101465.xyz"}))
 }
})
