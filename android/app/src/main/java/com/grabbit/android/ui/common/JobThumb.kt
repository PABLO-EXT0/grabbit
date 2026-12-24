package com.grabbit.android.ui.common

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import com.grabbit.android.core.JobList
import com.grabbit.android.data.model.DownloadJob
import com.grabbit.android.data.model.JobStatus
import com.grabbit.android.ui.stage.Pictures
import com.grabbit.android.ui.stage.Words
import com.grabbit.android.ui.theme.VesselShape
import com.grabbit.android.ui.theme.inkFor

/** The job's own picture, or null until there is one. */
@Composable
fun rememberJobPicture(job: DownloadJob, small: Boolean): ImageBitmap? {
    val context = LocalContext.current
    val pictures = remember(context) { Pictures.of(context) }
    val key = remember(job.id, job.createdAt, job.url) { Pictures.key(job) }
    val stamp = pictures.arrived[key]
    val found by produceState(pictures.cached(job, small), key, small, stamp, job.filePath, job.status) {
        value = pictures.find(job, small)
    }
    return remember(found) { found?.asImageBitmap() }
}

/** A download's picture, filled as far as it has arrived. */
@Composable
fun JobThumb(
    job: DownloadJob,
    modifier: Modifier = Modifier,
    small: Boolean = true,
    shape: Shape = VesselShape,
) {
    androidx.compose.runtime.key(job.id) {
        RiverPicture(
            rememberJobPicture(job, small),
            remember(job.url, job.pageUrl) { inkFor(JobList.siteOf(job)) },
            Words.label(job),
            modifier,
            level = if (job.status == JobStatus.DONE) 1f else job.progressPercent / 100f,
            paused = job.status == JobStatus.PAUSED,
            shape = shape,
        )
    }
}
