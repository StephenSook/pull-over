package com.stephensookra.pullover;

import androidx.annotation.NonNull;
import androidx.room.Dao;
import androidx.room.Database;
import androidx.room.Entity;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.PrimaryKey;
import androidx.room.Query;
import androidx.room.RoomDatabase;
import java.util.List;
import kotlinx.coroutines.flow.Flow;

@Database(entities = DriveDatabase.Episode.class, version = 1, exportSchema = false)
public abstract class DriveDatabase extends RoomDatabase {
    public abstract Episodes episodes();

    @Entity(tableName = "siren_episodes")
    public static class Episode {
        @PrimaryKey @NonNull public final String id;
        public final long startedMs;
        public final long durationMs;
        @NonNull public final String pattern;
        @NonNull public final String source;

        public Episode(@NonNull String id, long startedMs, long durationMs,
                @NonNull String pattern, @NonNull String source) {
            this.id = id;
            this.startedMs = startedMs;
            this.durationMs = durationMs;
            this.pattern = pattern;
            this.source = source;
        }
    }

    @Dao
    public interface Episodes {
        @Insert(onConflict = OnConflictStrategy.REPLACE)
        void save(Episode episode);

        @Query("SELECT * FROM siren_episodes ORDER BY startedMs DESC, id DESC")
        Flow<List<Episode>> observe();
    }
}
