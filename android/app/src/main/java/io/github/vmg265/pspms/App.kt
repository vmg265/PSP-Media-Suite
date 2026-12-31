package io.github.vmg265.pspms

import android.app.Application

class App : Application() {
    val model by lazy { AppModel(this) }
}
