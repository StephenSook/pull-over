package com.stephensookra.pullover

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/**
 * The screen a `pullover://pair` link opens. It has no window. It reads the link, leaves what
 * the link asks in the app's memory for the pairing screen, opens the app and closes.
 *
 * The link holds the pairing code, and Android keeps the first intent of a task, link and all,
 * in the Recents data on disk. So the link must never be the intent of the app's own task. This
 * screen takes the link in a task of its own that is in no Recents entry and is never saved
 * (see the manifest), and the intent it sends to the main screen is the plain launcher intent.
 */
class PairLinkActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val link = intent
        ReadLink.read(link?.action, link?.dataString, link?.flags ?: 0)
            ?.let { (application as PullOverApp).links.put(it) }
        // The same intent the launcher sends, so an open app comes to the front as it is.
        startActivity(
            Intent(Intent.ACTION_MAIN)
                .addCategory(Intent.CATEGORY_LAUNCHER)
                .setClass(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
        finish()
    }
}
